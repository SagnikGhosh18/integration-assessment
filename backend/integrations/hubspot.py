from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse
import secrets
import json
import base64
import asyncio
import httpx

import requests
from integrations.integration_item import IntegrationItem

from redis_client import add_key_value_redis, get_value_redis, delete_key_redis

# Credentials for hubspot authO connection
CLIENT_ID = '67dac0d2-bf0b-4b27-84d8-7917a7dbf4c6'
CLIENT_SECRET = '101c6b74-4f25-43a9-b472-309850107131'

# Access permissions
SCOPE = 'oauth crm.objects.contacts.read crm.objects.companies.read crm.objects.deals.read'

AUTHORIZATION_URI = f'https://app.hubspot.com/oauth/authorize'
REDIRECT_URI='http://localhost:8000/integrations/hubspot/oauth2callback'

# Function to connect backend with hubspot using authO. Redis is used for caching the state for further authorization. Function returns the authorization URL to frontend, which opens up a new window in the browser.
async def authorize_hubspot(user_id, org_id):
    state_data = {
        'state': secrets.token_urlsafe(32),
        'user_id': user_id,
        'org_id': org_id,
    }
    encoded_state = base64.urlsafe_b64encode(json.dumps(state_data).encode('utf-8')).decode('utf-8')
    auth_url = f'{AUTHORIZATION_URI}?client_id={CLIENT_ID}&scope={SCOPE}&redirect_uri={REDIRECT_URI}&state={encoded_state}'
    await asyncio.gather(
        add_key_value_redis(f'hubspot_state:{org_id}:{user_id}', json.dumps(state_data), expire=600),
    )
    return auth_url

# This function is triggered when hubspot authorization is completed and a redirection is required from hubspot. Hubspot returns code, state (which we sent from our backend to hubspot).
async def oauth2callback_hubspot(request: Request):
    if request.query_params.get('error'):
        raise HTTPException(status_code=400, detail=request.query_params.get('error_description'))
    
    code = request.query_params.get('code')
    encoded_state = request.query_params.get('state')
    state_data = json.loads(base64.urlsafe_b64decode(encoded_state).decode('utf-8'))
    original_state = state_data.get('state')
    user_id = state_data.get('user_id')
    org_id = state_data.get('org_id')
    saved_state = await asyncio.gather(
        get_value_redis(f'hubspot_state:{org_id}:{user_id}')
    )
    
    # If the returned state doesnot match the state we saved in redis using caching then we throw exception.
    if not saved_state or original_state != json.loads(saved_state[0]).get('state'):
        raise HTTPException(status_code=400, detail='State does not match.')
    
    # To get the access_token and refresh_token we send a new request to hubspot
    async with httpx.AsyncClient() as client:
        response, _ = await asyncio.gather(
            client.post(
                'https://api.hubapi.com/oauth/v1/token',
                data={
                    'grant_type': 'authorization_code',
                    'code': code,
                    'redirect_uri': REDIRECT_URI,
                    'client_id': CLIENT_ID,
                    'client_secret': CLIENT_SECRET
                },
            ),
            delete_key_redis(f'hubspot_state:{org_id}:{user_id}'),
        )
    
    # Storing the credentials (access_token and refresh_token)
    await add_key_value_redis(f'hubspot_credentials:{org_id}:{user_id}', json.dumps(response.json()), expire=600)

    close_window_script = """
    <html>
        <script>
            window.close();
        </script>
    </html>
    """
    return HTMLResponse(content=close_window_script)

# To get the stored credentials from redis
async def get_hubspot_credentials(user_id, org_id):
    credentials = await get_value_redis(f'hubspot_credentials:{org_id}:{user_id}')
    if not credentials:
        raise HTTPException(status_code=400, detail='No credentials found.')
    credentials = json.loads(credentials)
    await delete_key_redis(f'hubspot_credentials:{org_id}:{user_id}')
    
    return credentials

def create_integration_item_metadata_object(
    response_json: dict, item_type: str
) -> IntegrationItem:
    """Creates an integration metadata object from the HubSpot response"""
    properties = response_json.get('properties', {})
    
    # Determine name based on object type
    if item_type == 'Contact':
        firstname = properties.get('firstname', '')
        lastname = properties.get('lastname', '')
        name = f"{firstname} {lastname}".strip() or properties.get('email', 'Unknown Contact')
    elif item_type == 'Company':
        name = properties.get('name', properties.get('domain', 'Unknown Company'))
    elif item_type == 'Deal':
        name = properties.get('dealname', 'Unknown Deal')
    else:
        name = 'Unknown'
    
    integration_item_metadata = IntegrationItem(
        id=str(response_json.get('id', None)),
        name=name,
        type=item_type,
        creation_time=response_json.get('createdAt', None),
        last_modified_time=response_json.get('updatedAt', None),
    )
    
    return integration_item_metadata

def fetch_items(
    access_token: str, url: str, aggregated_response: list, object_type: str
):
    """Fetching the list of objects from HubSpot with pagination support"""
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
    }
    params = {'limit': 100}
    
    try:
        while url:
            response = requests.get(url, headers=headers, params=params)
            
            if response.status_code == 200:
                data = response.json()
                results = data.get('results', [])
                
                for item in results:
                    aggregated_response.append(item)
                
                # Check for pagination
                paging = data.get('paging', {})
                next_link = paging.get('next', {}).get('link')
                
                if next_link:
                    url = next_link
                    params = {}  # Next link already includes params
                else:
                    break
            else:
                print(f'Error fetching {object_type}: Status {response.status_code}, Response: {response.text}')
                break
    except Exception as e:
        print(f'Exception while fetching {object_type}: {e}')

async def get_items_hubspot(credentials) -> list[IntegrationItem]:
    """Aggregates all metadata relevant for a HubSpot integration"""
    credentials = json.loads(credentials)
    access_token = credentials.get('access_token')
    
    list_of_integration_item_metadata = []
    
    # Fetch contacts
    print('\n=== Fetching HubSpot Contacts ===')
    contacts_url = 'https://api.hubapi.com/crm/v3/objects/contacts'
    list_of_contacts = []
    fetch_items(access_token, contacts_url, list_of_contacts, 'Contacts')
    
    for contact in list_of_contacts:
        list_of_integration_item_metadata.append(
            create_integration_item_metadata_object(contact, 'Contact')
        )
    print(f'Fetched {len(list_of_contacts)} contacts')
    
    # Fetch companies
    print('\n=== Fetching HubSpot Companies ===')
    companies_url = 'https://api.hubapi.com/crm/v3/objects/companies'
    list_of_companies = []
    fetch_items(access_token, companies_url, list_of_companies, 'Companies')
    
    for company in list_of_companies:
        list_of_integration_item_metadata.append(
            create_integration_item_metadata_object(company, 'Company')
        )
    print(f'Fetched {len(list_of_companies)} companies')
    
    # Fetch deals
    print('\n=== Fetching HubSpot Deals ===')
    deals_url = 'https://api.hubapi.com/crm/v3/objects/deals'
    list_of_deals = []
    fetch_items(access_token, deals_url, list_of_deals, 'Deals')
    
    for deal in list_of_deals:
        list_of_integration_item_metadata.append(
            create_integration_item_metadata_object(deal, 'Deal')
        )
    print(f'Fetched {len(list_of_deals)} deals')
    
    # Print summary
    print('\n' + '='*60)
    print(f'TOTAL HUBSPOT ITEMS FETCHED: {len(list_of_integration_item_metadata)}')
    print('='*60)
    
    # Print detailed list
    print('\n=== DETAILED LIST OF INTEGRATION ITEMS ===')
    for idx, item in enumerate(list_of_integration_item_metadata, 1):
        print(f'{idx}. [{item.type}] {item.name} (ID: {item.id})')
        if item.creation_time:
            print(f'   Created: {item.creation_time}')
        if item.last_modified_time:
            print(f'   Updated: {item.last_modified_time}')
        print()
    
    return list_of_integration_item_metadata