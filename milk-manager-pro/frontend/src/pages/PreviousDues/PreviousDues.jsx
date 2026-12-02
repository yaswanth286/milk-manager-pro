import { useEffect, useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Wallet, Search, RefreshCw } from 'lucide-react';
import { usePageHeader } from '../../context/PageHeaderContext';
import { useToast } from '../../context/ToastContext';
import { getPreviousDues } from '../../services/billService';
import { createPayment } from '../../services/paymentService';
import { formatCurrency, formatDateDisplay, todayISO } from '../../utils/format';

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

export default function PreviousDues() {
  usePageHeader('Previous Due Bills', 'Check and collect outstanding amounts from earlier months');
  const toast = useToast();
  const [data, setData] = useState({ customers: [], total_due: 0, customer_count: 0 });
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [expanded, setExpanded] = useState({});
  const [paying, setPaying] = useState(null);
  const [payment, setPayment] = useState({ amount: '', date: todayISO(), method: 'cash', notes: '' });
  const [saving, setSaving] = useState(false);

  const refresh = () => {
    setLoading(true);
    getPreviousDues().then(setData).catch((err) => {
      toast.error(err.response?.data?.detail || 'Unable to load previous dues');
    }).finally(() => setLoading(false));
  };
  useEffect(() => { refresh(); }, []);

  const visible = useMemo(() => data.customers.filter((c) => {
    const matchesSearch = c.customer_name.toLowerCase().includes(search.toLowerCase()) ||
      (c.customer_code || '').toLowerCase().includes(search.toLowerCase());
    const hasPayments = c.months.some((m) => m.payments > 0);
    const matchesFilter = filter === 'all' || (filter === 'partial' ? hasPayments : !hasPayments);
    return matchesSearch && matchesFilter;
  }), [data.customers, search, filter]);

  const submitPayment = async (customer) => {
    const amount = Number(payment.amount);
    if (!amount || amount <= 0) {
      toast.error('Enter a valid payment amount');
      return;
    }
    if (amount > customer.total_due + 0.009) {
      toast.error('Payment cannot be greater than the previous due amount');
      return;
    }
    setSaving(true);
    try {
      await createPayment({
        customer_id: customer.customer_id,
        amount,
        date: payment.date,
        method: payment.method,
        notes: payment.notes || 'Payment against previous dues',
      });
      toast.success('Payment recorded. Previous due updated.');
      setPaying(null);
      setPayment({ amount: '', date: todayISO(), method: 'cash', notes: '' });
      refresh();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to record payment');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <div className="kpi-grid mb-12" style={{ gridTemplateColumns: 'repeat(2, 1fr)' }}>
        <div className="kpi-card">
          <div className="kpi-icon"><Wallet size={18} /></div>
          <div className="kpi-label">Total Previous Due</div>
          <div className="kpi-value">{formatCurrency(data.total_due)}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-icon"><Wallet size={18} /></div>
          <div className="kpi-label">Customers With Due</div>
          <div className="kpi-value">{data.customer_count}</div>
        </div>
      </div>

      <div className="search-bar">
        <Search size={17} color="var(--color-text-faint)" />
        <input placeholder="Search customer..." value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      <div className="tab-row">
        {[['all', 'All Due'], ['partial', 'Partially Paid'], ['unpaid', 'Unpaid']].map(([key, label]) => (
          <button key={key} className={`tab-btn ${filter === key ? 'active' : ''}`} onClick={() => setFilter(key)}>{label}</button>
        ))}
        <button className="btn btn-outline btn-sm" onClick={refresh} style={{ marginLeft: 'auto' }}><RefreshCw size={14} /> Refresh</button>
      </div>

      {loading && <div className="card text-muted">Loading previous dues...</div>}
      {!loading && visible.length === 0 && (
        <div className="card" style={{ textAlign: 'center', padding: 28 }}>
          <Wallet size={26} color="var(--color-text-faint)" />
          <div style={{ fontWeight: 700, marginTop: 8 }}>No previous dues found</div>
          <div className="text-sm text-muted">Customers with an outstanding balance from earlier months will appear here.</div>
        </div>
      )}

      {visible.map((customer) => {
        const isExpanded = !!expanded[customer.customer_id];
        return (
          <div className="card mb-12" key={customer.customer_id}>
            <div className="flex-between" style={{ gap: 12, alignItems: 'center' }}>
              <button className="btn btn-ghost" style={{ padding: 0, textAlign: 'left', flex: 1, justifyContent: 'flex-start' }}
                onClick={() => setExpanded((v) => ({ ...v, [customer.customer_id]: !v[customer.customer_id] }))}>
                {isExpanded ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
                <span>
                  <strong>{customer.customer_name}</strong>
                  <span className="text-sm text-muted" style={{ display: 'block' }}>{customer.customer_code || 'Customer'}{customer.mobile ? ` · ${customer.mobile}` : ''}</span>
                </span>
              </button>
              <div style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                <div className="balance text-danger">{formatCurrency(customer.total_due)}</div>
                <div className="text-sm text-muted">Previous due</div>
              </div>
            </div>

            <div className="flex-gap mt-12">
              <button className="btn btn-primary btn-sm" onClick={() => {
                setPaying(paying === customer.customer_id ? null : customer.customer_id);
                setPayment({ amount: String(customer.total_due), date: todayISO(), method: 'cash', notes: 'Payment against previous dues' });
              }}><Wallet size={14} /> Record Payment</button>
              <button className="btn btn-outline btn-sm" onClick={() => setExpanded((v) => ({ ...v, [customer.customer_id]: !v[customer.customer_id] }))}>View Monthly Details</button>
            </div>

            {paying === customer.customer_id && (
              <div className="form-section mt-12">
                <div className="section-title">Record payment for previous dues</div>
                <div className="form-row">
                  <div className="form-group">
                    <label>Amount (₹)</label>
                    <input className="form-control" type="number" min="0.01" step="0.01" max={customer.total_due} value={payment.amount} onChange={(e) => setPayment((v) => ({ ...v, amount: e.target.value }))} />
                  </div>
                  <div className="form-group">
                    <label>Date</label>
                    <input className="form-control" type="date" value={payment.date} onChange={(e) => setPayment((v) => ({ ...v, date: e.target.value }))} />
                  </div>
                </div>
                <div className="form-row">
                  <div className="form-group">
                    <label>Method</label>
                    <select className="form-control" value={payment.method} onChange={(e) => setPayment((v) => ({ ...v, method: e.target.value }))}>
                      <option value="cash">Cash</option><option value="upi">UPI</option><option value="bank_transfer">Bank Transfer</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label>Notes</label>
                    <input className="form-control" value={payment.notes} onChange={(e) => setPayment((v) => ({ ...v, notes: e.target.value }))} />
                  </div>
                </div>
                <div className="flex-gap">
                  <button className="btn btn-primary" disabled={saving} onClick={() => submitPayment(customer)}>{saving ? 'Saving...' : 'Save Payment'}</button>
                  <button className="btn btn-outline" onClick={() => setPaying(null)}>Cancel</button>
                </div>
              </div>
            )}

            {isExpanded && (
              <div className="table-scroll mt-12">
                <table className="data-table">
                  <thead><tr><th>Month</th><th>Opening</th><th>Milk</th><th>Products</th><th>Paid</th><th>Due</th></tr></thead>
                  <tbody>
                    {customer.months.map((m) => (
                      <tr key={`${m.year}-${m.month}`}>
                        <td>{MONTHS[m.month - 1]} {m.year}</td>
                        <td>{formatCurrency(m.opening_balance)}</td>
                        <td>{formatCurrency(m.milk_charges)}</td>
                        <td>{formatCurrency(m.product_charges)}</td>
                        <td className="text-success">{formatCurrency(m.payments)}</td>
                        <td style={{ fontWeight: 700, color: m.closing_balance > 0 ? 'var(--color-danger)' : 'var(--color-success)' }}>{formatCurrency(m.closing_balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="text-sm text-muted mt-12">Payments are included in the month they were recorded. The running balance carries forward month by month.</div>
                {customer.payments_received_this_month > 0 && (
                  <div className="form-info mt-12">
                    {formatCurrency(customer.payments_received_this_month)} received this month has been applied to these older dues first.
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
