import api from './api';

export const listCustomers = (search = '', activeOnly = false) =>
  api
    .get('/customers', { params: { search: search || undefined, active_only: activeOnly } })
    .then((res) => res.data);

export const getCustomer = (id) => api.get(`/customers/${id}`).then((res) => res.data);

export const createCustomer = (payload) => api.post('/customers', payload).then((res) => res.data);

export const updateCustomer = (id, payload) => api.put(`/customers/${id}`, payload).then((res) => res.data);

export const deleteCustomer = (id) => api.delete(`/customers/${id}`);

export const permanentDeleteCustomer = (id) =>
  api.delete(`/customers/${id}/permanent`).then((res) => res.data);

export const getCustomerRecordSummary = (id) =>
  api.get(`/customers/${id}/record-summary`).then((res) => res.data);

export const getCustomerConsumption = (id, year, month) =>
  api.get(`/customers/${id}/consumption`, { params: { year, month } }).then((res) => res.data);


export const getDefaultRateHistory = () =>
  api.get('/customers/rates/default/history').then((res) => res.data);

export const addDefaultRate = (payload) =>
  api.post('/customers/rates/default', payload).then((res) => res.data);

export const getCustomerRateHistory = (id) =>
  api.get(`/customers/${id}/rates`).then((res) => res.data);

export const addCustomerRate = (id, payload) =>
  api.post(`/customers/${id}/rates`, payload).then((res) => res.data);

export const getCustomerEffectiveRate = (id, forDate) =>
  api.get(`/customers/${id}/rates/current`, { params: { for_date: forDate } }).then((res) => res.data);


export const getCustomRateCustomers = () =>
  api.get('/customers/rates/custom-customers').then((res) => res.data);
