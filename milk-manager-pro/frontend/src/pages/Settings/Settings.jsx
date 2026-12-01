import { useEffect, useState } from 'react';
import { User, Palette, IndianRupee, Users, Package } from 'lucide-react';
import { usePageHeader } from '../../context/PageHeaderContext';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import ThemeToggle from '../../components/ui/ThemeToggle';
import {
  listCustomers,
  getDefaultRateHistory,
  addDefaultRate,
  getCustomerRateHistory,
  addCustomerRate,
  getCustomRateCustomers,
} from '../../services/customerService';
import { todayISO } from '../../utils/format';
import { listProducts, getProductRateHistory, addProductRate } from '../../services/productService';

export default function Settings() {
  usePageHeader('Settings', 'Account, appearance and pricing management');
  const { user, logout } = useAuth();
  const toast = useToast();

  const [customers, setCustomers] = useState([]);
  const [defaultHistory, setDefaultHistory] = useState([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState('');
  const [customerHistory, setCustomerHistory] = useState([]);
  const [defaultRate, setDefaultRate] = useState('');
  const [defaultDate, setDefaultDate] = useState(todayISO());
  const [customerRate, setCustomerRate] = useState('');
  const [customerDate, setCustomerDate] = useState(todayISO());
  const [useDefault, setUseDefault] = useState(false);
  const [savingDefault, setSavingDefault] = useState(false);
  const [savingCustomer, setSavingCustomer] = useState(false);
  const [customRateCustomers, setCustomRateCustomers] = useState([]);
  const [products, setProducts] = useState([]);
  const [selectedProductId, setSelectedProductId] = useState('');
  const [productHistory, setProductHistory] = useState([]);
  const [productPrice, setProductPrice] = useState('');
  const [productDate, setProductDate] = useState(todayISO());
  const [savingProduct, setSavingProduct] = useState(false);

  const loadDefaultHistory = async () => {
    const rows = await getDefaultRateHistory();
    setDefaultHistory(rows);
  };

  useEffect(() => {
    Promise.all([listCustomers(), getDefaultRateHistory(), listProducts(true), getCustomRateCustomers()])
      .then(([customerRows, rateRows, productRows, customRows]) => {
        setCustomers(customerRows);
        setDefaultHistory(rateRows);
        setProducts(productRows);
        setCustomRateCustomers(customRows);
        if (customerRows.length) setSelectedCustomerId(String(customerRows[0].id));
        if (productRows.length) setSelectedProductId(String(productRows[0].id));
      })
      .catch(() => toast.error('Unable to load pricing settings.'));
  }, []);

  useEffect(() => {
    if (!selectedCustomerId) {
      setCustomerHistory([]);
      return;
    }
    getCustomerRateHistory(selectedCustomerId)
      .then(setCustomerHistory)
      .catch(() => toast.error('Unable to load this customer rate history.'));
  }, [selectedCustomerId]);

  const handleDefaultRate = async (e) => {
    e.preventDefault();
    const value = Number(defaultRate);
    if (!Number.isFinite(value) || value <= 0) {
      toast.error('Enter a valid rate greater than zero.');
      return;
    }
    setSavingDefault(true);
    try {
      await addDefaultRate({ rate_per_litre: value, effective_from: defaultDate });
      setDefaultRate('');
      await loadDefaultHistory();
      toast.success('Default milk rate added. It applies to customers using the default rate.');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to save default rate.');
    } finally {
      setSavingDefault(false);
    }
  };

  const handleCustomerRate = async (e) => {
    e.preventDefault();
    const value = useDefault ? null : Number(customerRate);
    if (!useDefault && (!Number.isFinite(value) || value <= 0)) {
      toast.error('Enter a valid customer rate or choose Use default rate.');
      return;
    }
    setSavingCustomer(true);
    try {
      await addCustomerRate(selectedCustomerId, {
        rate_per_litre: value,
        effective_from: customerDate,
      });
      setCustomerRate('');
      setUseDefault(false);
      setCustomerHistory(await getCustomerRateHistory(selectedCustomerId));
      toast.success(useDefault ? 'Customer will use the default rate from this date.' : 'Customer rate saved.');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to save customer rate.');
    } finally {
      setSavingCustomer(false);
    }
  };


  useEffect(() => {
    if (!selectedProductId) {
      setProductHistory([]);
      return;
    }
    getProductRateHistory(selectedProductId)
      .then(setProductHistory)
      .catch(() => toast.error('Unable to load product price history.'));
  }, [selectedProductId]);

  const handleProductPrice = async (e) => {
    e.preventDefault();
    const value = Number(productPrice);
    if (!Number.isFinite(value) || value < 0) {
      toast.error('Enter a valid product price.');
      return;
    }
    setSavingProduct(true);
    try {
      await addProductRate(selectedProductId, {
        price_per_unit: value,
        effective_from: productDate,
      });
      setProductPrice('');
      setProductHistory(await getProductRateHistory(selectedProductId));
      toast.success('Product price saved. It will apply to all customers from the selected date.');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to save product price.');
    } finally {
      setSavingProduct(false);
    }
  };

  const formatRate = (rate) => rate == null ? 'Use default rate' : `₹${Number(rate).toFixed(2)}/L`;

  return (
    <div>
      <div className="card mb-12">
        <div className="flex-gap section-title" style={{ margin: '0 0 14px' }}>
          <User size={16} /> Account
        </div>
        <div className="text-sm text-muted">Logged in as</div>
        <div style={{ fontWeight: 700, fontSize: '1.05rem' }}>
          {user?.full_name || user?.username}
        </div>
        <div className="text-sm text-muted">@{user?.username} · {user?.role}</div>
        <button className="btn btn-danger btn-block mt-16" onClick={logout}>
          Log Out
        </button>
      </div>

      <div className="card mb-12">
        <div className="flex-between">
          <div className="flex-gap section-title" style={{ margin: 0 }}>
            <Palette size={16} /> Appearance
          </div>
          <ThemeToggle />
        </div>
        <div className="text-sm text-muted mt-12">
          Switch between light and dark mode. Your choice is remembered on this device.
        </div>
      </div>

      <div className="card mb-12">
        <div className="flex-gap section-title" style={{ margin: '0 0 8px' }}>
          <IndianRupee size={16} /> Default Milk Rate
        </div>
        <p className="text-sm text-muted">
          This rate applies to every customer unless that customer has a custom rate.
          Changes affect deliveries on or after the effective date only.
        </p>
        <form onSubmit={handleDefaultRate}>
          <div className="form-row">
            <div className="form-group">
              <label>Rate per litre (₹)</label>
              <input className="form-control" type="number" min="0.01" step="0.01"
                value={defaultRate} onChange={(e) => setDefaultRate(e.target.value)}
                placeholder="e.g. 70" required />
            </div>
            <div className="form-group">
              <label>Effective from</label>
              <input className="form-control" type="date" value={defaultDate}
                onChange={(e) => setDefaultDate(e.target.value)} required />
            </div>
          </div>
          <button className="btn btn-primary btn-block" disabled={savingDefault}>
            {savingDefault ? 'Saving…' : 'Add Default Rate'}
          </button>
        </form>

        <div className="section-title mt-16">Default rate history</div>
        {defaultHistory.length === 0 ? (
          <p className="text-sm text-muted">No default rate has been added yet. Until then, existing customer rates are used as a fallback.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead><tr><th>Effective from</th><th>Rate</th></tr></thead>
              <tbody>
                {defaultHistory.map((row) => (
                  <tr key={row.id}><td>{row.effective_from}</td><td>{formatRate(row.rate_per_litre)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>



      <div className="card mb-12">
        <div className="flex-gap section-title" style={{ margin: '0 0 8px' }}>
          <Users size={16} /> Customers on Custom Milk Rates
        </div>
        {customRateCustomers.length === 0 ? (
          <p className="text-sm text-muted">No customers currently have a custom milk rate.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead><tr><th>Customer</th><th>Custom rate</th><th>Since</th></tr></thead>
              <tbody>
                {customRateCustomers.map((customer) => (
                  <tr key={customer.customer_id}>
                    <td>{customer.customer_name}</td>
                    <td>₹{Number(customer.rate_per_litre).toFixed(2)}/L</td>
                    <td>{customer.effective_from}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card mb-12">
        <div className="flex-gap section-title" style={{ margin: '0 0 8px' }}>
          <Package size={16} /> Other Products Pricing
        </div>
        <p className="text-sm text-muted">
          Each product has one common price for every customer. A new price applies only to sales dated on or after its effective date. Previous sales keep their saved price.
        </p>
        {products.length === 0 ? (
          <p className="text-sm text-muted">Add a product first in Other Products to manage its price.</p>
        ) : (
          <>
            <div className="form-group">
              <label>Product</label>
              <select className="form-control" value={selectedProductId}
                onChange={(e) => setSelectedProductId(e.target.value)}>
                {products.map((product) => (
                  <option key={product.id} value={product.id}>{product.name} ({product.unit})</option>
                ))}
              </select>
            </div>
            {selectedProductId && (
              <>
                <form onSubmit={handleProductPrice}>
                  <div className="form-row">
                    <div className="form-group">
                      <label>Common price (₹ per {products.find((p) => String(p.id) === String(selectedProductId))?.unit || 'unit'})</label>
                      <input className="form-control" type="number" min="0" step="0.01"
                        value={productPrice} onChange={(e) => setProductPrice(e.target.value)}
                        placeholder="Enter selling price" required />
                    </div>
                    <div className="form-group">
                      <label>Effective from</label>
                      <input className="form-control" type="date" value={productDate}
                        onChange={(e) => setProductDate(e.target.value)} required />
                    </div>
                  </div>
                  <button className="btn btn-primary btn-block" disabled={savingProduct}>
                    {savingProduct ? 'Saving…' : 'Add Product Price'}
                  </button>
                </form>
                <div className="section-title mt-16">Price history</div>
                {productHistory.length === 0 ? (
                  <p className="text-sm text-muted">No price has been configured for this product yet. Add its starting price above before recording sales.</p>
                ) : (
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead><tr><th>Effective from</th><th>Common price</th></tr></thead>
                      <tbody>
                        {productHistory.map((row) => (
                          <tr key={row.id}><td>{row.effective_from}</td><td>₹{Number(row.price_per_unit).toFixed(2)}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </>
        )}
      </div>

      <div className="card mb-12">
        <div className="flex-gap section-title" style={{ margin: '0 0 8px' }}>
          <Users size={16} /> Individual Customer Rates
        </div>
        <p className="text-sm text-muted">
          Add a custom rate for one customer, or switch them back to the default rate.
          A custom rate stays active until another customer rate change is recorded.
        </p>
        <div className="form-group">
          <label>Customer</label>
          <select className="form-control" value={selectedCustomerId}
            onChange={(e) => setSelectedCustomerId(e.target.value)}>
            {customers.map((customer) => (
              <option key={customer.id} value={customer.id}>{customer.name}</option>
            ))}
          </select>
        </div>

        {selectedCustomerId && (
          <>
            <form onSubmit={handleCustomerRate}>
              <div className="form-group">
                <label>Custom rate per litre (₹)</label>
                <input className="form-control" type="number" min="0.01" step="0.01"
                  value={customerRate} onChange={(e) => setCustomerRate(e.target.value)}
                  placeholder="Enter customer-specific rate" disabled={useDefault} />
              </div>
              <div className="checkbox-row" style={{ marginBottom: 12 }}>
                <input id="use-default-rate" type="checkbox" checked={useDefault}
                  onChange={(e) => setUseDefault(e.target.checked)} />
                <label htmlFor="use-default-rate" style={{ margin: 0 }}>Use default rate from this date</label>
              </div>
              <div className="form-group">
                <label>Effective from</label>
                <input className="form-control" type="date" value={customerDate}
                  onChange={(e) => setCustomerDate(e.target.value)} required />
              </div>
              <button className="btn btn-primary btn-block" disabled={savingCustomer}>
                {savingCustomer ? 'Saving…' : 'Save Customer Rate'}
              </button>
            </form>

            <div className="section-title mt-16">Rate history</div>
            {customerHistory.length === 0 ? (
              <p className="text-sm text-muted">No individual rate changes. This customer follows the default rate when one is available.</p>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead><tr><th>Effective from</th><th>Rate</th></tr></thead>
                  <tbody>
                    {customerHistory.map((row) => (
                      <tr key={row.id}><td>{row.effective_from}</td><td>{formatRate(row.rate_per_litre)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
