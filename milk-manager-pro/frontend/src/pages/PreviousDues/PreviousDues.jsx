import { useEffect, useMemo, useState } from 'react';
import { Wallet, Search, RefreshCw } from 'lucide-react';
import { usePageHeader } from '../../context/PageHeaderContext';
import { useToast } from '../../context/ToastContext';
import { getPreviousDues } from '../../services/billService';
import { createPayment } from '../../services/paymentService';
import { formatCurrency, todayISO } from '../../utils/format';

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

export default function PreviousDues() {
  usePageHeader('Previous Due Bills', 'View each customer’s monthly bill and payment status');
  const toast = useToast();
  const [data, setData] = useState({ customers: [] });
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [selectedCustomerId, setSelectedCustomerId] = useState('');
  const [paying, setPaying] = useState(false);
  const [payment, setPayment] = useState({
    amount: '',
    date: todayISO(),
    method: 'cash',
    notes: 'Payment against previous dues',
  });
  const [saving, setSaving] = useState(false);

  const refresh = () => {
    setLoading(true);
    getPreviousDues()
      .then((result) => {
        setData(result);
        setSelectedCustomerId((current) => {
          if (current && result.customers.some((c) => String(c.customer_id) === String(current))) {
            return current;
          }
          return '';
        });
      })
      .catch((err) => toast.error(err.response?.data?.detail || 'Unable to load monthly bills'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { refresh(); }, []);

  const visibleCustomers = useMemo(() => data.customers.filter((customer) => {
    const term = search.trim().toLowerCase();
    return !term ||
      customer.customer_name.toLowerCase().includes(term) ||
      (customer.customer_code || '').toLowerCase().includes(term) ||
      (customer.mobile || '').toLowerCase().includes(term);
  }), [data.customers, search]);

  const selectedCustomer = data.customers.find(
    (customer) => String(customer.customer_id) === String(selectedCustomerId)
  );

  const submitPayment = async () => {
    const amount = Number(payment.amount);
    if (!selectedCustomer || !Number.isFinite(amount) || amount <= 0) {
      toast.error('Enter a valid payment amount');
      return;
    }
    if (amount > selectedCustomer.total_due + 0.009) {
      toast.error('Payment cannot be greater than the outstanding due');
      return;
    }

    setSaving(true);
    try {
      await createPayment({
        customer_id: selectedCustomer.customer_id,
        amount,
        date: payment.date,
        method: payment.method,
        notes: payment.notes || 'Payment against previous dues',
      });
      toast.success('Payment recorded successfully');
      setPaying(false);
      setPayment({ amount: '', date: todayISO(), method: 'cash', notes: 'Payment against previous dues' });
      refresh();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to record payment');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <div className="card mb-12">
        <div className="section-title">Select Customer</div>
        <div className="search-bar">
          <Search size={17} color="var(--color-text-faint)" />
          <input
            placeholder="Search by customer name, code or mobile..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        <select
          className="form-control"
          value={selectedCustomerId}
          onChange={(event) => {
            setSelectedCustomerId(event.target.value);
            setPaying(false);
          }}
        >
          <option value="">Choose a customer</option>
          {visibleCustomers.map((customer) => (
            <option key={customer.customer_id} value={customer.customer_id}>
              {customer.customer_name}{customer.customer_code ? ` (${customer.customer_code})` : ''}
            </option>
          ))}
        </select>
        <button className="btn btn-outline btn-sm mt-12" onClick={refresh} disabled={loading}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {loading && <div className="card text-muted">Loading customer bills...</div>}

      {!loading && !selectedCustomer && (
        <div className="card" style={{ textAlign: 'center', padding: 28 }}>
          <Wallet size={26} color="var(--color-text-faint)" />
          <div style={{ fontWeight: 700, marginTop: 8 }}>Select a customer</div>
          <div className="text-sm text-muted">Their monthly bills and payment status will appear here.</div>
        </div>
      )}

      {!loading && selectedCustomer && (
        <>
          <div className="card mb-12">
            <div className="flex-between" style={{ gap: 12, alignItems: 'center' }}>
              <div>
                <strong>{selectedCustomer.customer_name}</strong>
                <div className="text-sm text-muted">
                  {selectedCustomer.customer_code || 'Customer'}
                  {selectedCustomer.mobile ? ` · ${selectedCustomer.mobile}` : ''}
                </div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div className="balance" style={{ color: selectedCustomer.total_due > 0 ? 'var(--color-danger)' : 'var(--color-success)' }}>
                  {formatCurrency(selectedCustomer.total_due)}
                </div>
                <div className="text-sm text-muted">Outstanding due</div>
              </div>
            </div>

            {selectedCustomer.total_due > 0.009 && (
              <button
                className="btn btn-primary btn-sm mt-12"
                onClick={() => {
                  setPaying((value) => !value);
                  setPayment({
                    amount: String(selectedCustomer.total_due),
                    date: todayISO(),
                    method: 'cash',
                    notes: 'Payment against previous dues',
                  });
                }}
              >
                <Wallet size={14} /> Record Payment
              </button>
            )}

            {paying && (
              <div className="form-section mt-12">
                <div className="section-title">Record Customer Payment</div>
                <div className="form-row">
                  <div className="form-group">
                    <label>Amount (₹)</label>
                    <input
                      className="form-control"
                      type="number"
                      min="0.01"
                      step="0.01"
                      max={selectedCustomer.total_due}
                      value={payment.amount}
                      onChange={(event) => setPayment((value) => ({ ...value, amount: event.target.value }))}
                    />
                  </div>
                  <div className="form-group">
                    <label>Date</label>
                    <input
                      className="form-control"
                      type="date"
                      value={payment.date}
                      onChange={(event) => setPayment((value) => ({ ...value, date: event.target.value }))}
                    />
                  </div>
                </div>
                <div className="form-row">
                  <div className="form-group">
                    <label>Method</label>
                    <select
                      className="form-control"
                      value={payment.method}
                      onChange={(event) => setPayment((value) => ({ ...value, method: event.target.value }))}
                    >
                      <option value="cash">Cash</option>
                      <option value="upi">UPI</option>
                      <option value="bank_transfer">Bank Transfer</option>
                      <option value="other">Other</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label>Notes</label>
                    <input
                      className="form-control"
                      value={payment.notes}
                      onChange={(event) => setPayment((value) => ({ ...value, notes: event.target.value }))}
                    />
                  </div>
                </div>
                <div className="flex-gap">
                  <button className="btn btn-primary" disabled={saving} onClick={submitPayment}>
                    {saving ? 'Saving...' : 'Save Payment'}
                  </button>
                  <button className="btn btn-outline" onClick={() => setPaying(false)}>Cancel</button>
                </div>
                <div className="text-sm text-muted mt-12">
                  Payments are applied to the oldest outstanding month first.
                </div>
              </div>
            )}
          </div>

          <div className="card">
            <div className="flex-between mb-12">
              <div className="section-title" style={{ marginBottom: 0 }}>Monthly Bill History</div>
              <span className="text-sm text-muted">{selectedCustomer.months.length} months</span>
            </div>

            {selectedCustomer.opening_balance_due > 0.009 && (
              <div className="form-info mb-12">
                Opening balance from before monthly records: {formatCurrency(selectedCustomer.opening_balance_due)}
              </div>
            )}

            {selectedCustomer.months.length === 0 ? (
              <div className="text-sm text-muted" style={{ padding: 16, textAlign: 'center' }}>
                No monthly bills found for this customer.
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th>Bill Amount</th>
                      <th>Paid</th>
                      <th>Due</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedCustomer.months.slice().reverse().map((month) => (
                      <tr key={`${month.year}-${month.month}`}>
                        <td>{MONTHS[month.month - 1]} {month.year}</td>
                        <td>{formatCurrency(month.bill_amount)}</td>
                        <td className="text-success">{formatCurrency(month.paid_amount)}</td>
                        <td style={{ fontWeight: 700, color: month.due_amount > 0.009 ? 'var(--color-danger)' : 'var(--color-success)' }}>
                          {formatCurrency(month.due_amount)}
                        </td>
                        <td>
                          <span style={{
                            display: 'inline-block',
                            padding: '4px 8px',
                            borderRadius: 6,
                            fontSize: 12,
                            fontWeight: 700,
                            color: month.status === 'paid' ? 'var(--color-success)' : month.status === 'partial' ? 'var(--color-warning)' : 'var(--color-danger)',
                            background: month.status === 'paid' ? 'var(--color-success-bg)' : month.status === 'partial' ? 'var(--color-warning-bg)' : 'var(--color-danger-bg)',
                          }}>
                            {month.status === 'paid' ? 'Paid' : month.status === 'partial' ? 'Partial' : 'Unpaid'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="text-sm text-muted mt-12">
              Milk and unpaid product purchases are included in each month’s bill. Payments are allocated to the oldest outstanding month first, so a later payment can clear an earlier month’s due.
            </div>
          </div>
        </>
      )}
    </div>
  );
}
