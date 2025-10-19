import { useState } from 'react';
import {
    Box,
    Button,
    Table,
    TableBody,
    TableCell,
    TableContainer,
    TableHead,
    TableRow,
    Paper,
    Typography,
    Chip,
} from '@mui/material';
import axios from 'axios';

const endpointMapping = {
    'Notion': 'notion',
    'Airtable': 'airtable',
    'HubSpot': 'hubspot',
};

export const DataForm = ({ integrationType, credentials }) => {
    const [loadedData, setLoadedData] = useState(null);
    const endpoint = endpointMapping[integrationType];

    const handleLoad = async () => {
        try {
            const formData = new FormData();
            formData.append('credentials', JSON.stringify(credentials));
            const response = await axios.post(`http://localhost:8000/integrations/${endpoint}/load`, formData);
            const data = response.data;
            setLoadedData(data);
        } catch (e) {
            alert(e?.response?.data?.detail);
        }
    }

    const formatDate = (dateString) => {
        if (!dateString) return 'N/A';
        return new Date(dateString).toLocaleString();
    };

    const getTypeColor = (type) => {
        switch(type) {
            case 'Contact': return 'primary';
            case 'Company': return 'success';
            case 'Deal': return 'warning';
            case 'Base': return 'info';
            case 'Table': return 'secondary';
            default: return 'default';
        }
    };

    return (
        <Box display='flex' justifyContent='center' alignItems='center' flexDirection='column' width='100%' sx={{mt: 2}}>
            <Box display='flex' flexDirection='row' gap={2} sx={{mb: 2}}>
                <Button
                    onClick={handleLoad}
                    variant='contained'
                    color='primary'
                >
                    Load Data
                </Button>
                <Button
                    onClick={() => setLoadedData(null)}
                    variant='outlined'
                    color='secondary'
                >
                    Clear Data
                </Button>
            </Box>

            {loadedData && Array.isArray(loadedData) && loadedData.length > 0 && (
                <Box sx={{width: '100%', mt: 2}}>
                    <Typography variant='h6' sx={{mb: 2}}>
                        Loaded {loadedData.length} {integrationType} Items
                    </Typography>
                    <TableContainer component={Paper} sx={{maxHeight: 600}}>
                        <Table stickyHeader>
                            <TableHead>
                                <TableRow>
                                    <TableCell><strong>#</strong></TableCell>
                                    <TableCell><strong>Type</strong></TableCell>
                                    <TableCell><strong>Name</strong></TableCell>
                                    <TableCell><strong>ID</strong></TableCell>
                                    <TableCell><strong>Created</strong></TableCell>
                                    <TableCell><strong>Last Modified</strong></TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {loadedData.map((item, index) => (
                                    <TableRow key={item.id || index} hover>
                                        <TableCell>{index + 1}</TableCell>
                                        <TableCell>
                                            <Chip 
                                                label={item.type} 
                                                color={getTypeColor(item.type)} 
                                                size='small'
                                            />
                                        </TableCell>
                                        <TableCell>{item.name || 'N/A'}</TableCell>
                                        <TableCell sx={{fontFamily: 'monospace', fontSize: '0.85rem'}}>
                                            {item.id}
                                        </TableCell>
                                        <TableCell sx={{fontSize: '0.85rem'}}>
                                            {formatDate(item.creation_time)}
                                        </TableCell>
                                        <TableCell sx={{fontSize: '0.85rem'}}>
                                            {formatDate(item.last_modified_time)}
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </TableContainer>
                </Box>
            )}

            {loadedData && Array.isArray(loadedData) && loadedData.length === 0 && (
                <Typography variant='body1' color='text.secondary' sx={{mt: 2}}>
                    No items found.
                </Typography>
            )}
        </Box>
    );
}
