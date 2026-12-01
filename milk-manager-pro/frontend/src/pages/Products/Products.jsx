/**
 * Products.jsx
 * -------------
 * Two-tab page:
 *   • "Products"  — catalogue management (add / edit / activate / deactivate)
 *   • "Sales"     — record a sale + full history with filters, edit, delete
 */

import { useEffect, useState, useCallback } from 'react';
import { motion } from 'framer-motion';
import {
  Plus, Pencil, Package, ShoppingCart, Search,
  Check, X as XIcon, Trash2,
} from 'lucide-react';
import { usePageHeader } from '../../context/PageHeaderContext';
import { useToast } from '../../context/ToastContext';
import {
  listProducts, createProduct, updateProduct,
  listSales, createSale, updateSale, deleteSale, getProductEffectiveRate,
  addProductRate,
} from '../../services/productService';
import { listCustomers } from '../../services/customerService';
import { formatCurrency, formatDateShort, todayISO } from '../../utils/format';
import { MONTH_NAMES } from '../../constants';
import EmptyState from '../../components/ui/EmptyState';
import { SkeletonRows, SkeletonCard } from '../../components/ui/Skeleton';
import Modal from '../../components/ui/Modal';

/* ── Common unit options ─────────────────────────────────────────────── */
const UNITS = ['g', 'kg', 'ml', 'litre', 'piece'];

/* ── Small shared helpers ────────────────────────────────────────────── */
function firstOfMonth() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`;
}

/* ==================================================================== */
/* MAIN PAGE                                                              */
/* ==================================================================== */

export default function Products() {
  usePageHeader('Other Products', 'Manage products and record customer sales');
  const [tab, setTab] = useState('sales');

  return (
    <div>
      <div className="tab-row no-print">
        <button
          className={`tab-btn ${tab === 'sales' ? 'active' : ''}`}
          onClick={() => setTab('sales')}
        >
          <ShoppingCart size={14} style={{ marginRight: 4, verticalAlign: -2 }} />
          Sales
        </button>
        <button
          className={`tab-btn ${tab === 'products' ? 'active' : ''}`}
          onClick={() => setTab('products')}
        >
          <Package size={14} style={{ marginRight: 4, verticalAlign: -2 }} />
          Products
        </button>
      </div>

      {tab === 'products' && <ProductsTab />}
      {tab === 'sales'    && <SalesTab />}
    </div>
  );
}

/* ==================================================================== */
/* PRODUCTS TAB                                                           */
/* ==================================================================== */

function ProductsTab() {
  const toast = useToast();
  const [products, setProducts] = useState([]);
  const [loading,  setLoading]  = useState(true);
  const [search,   setSearch]   = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [editing,   setEditing]   = useState(null); // null = new, else product object

  const refresh = useCallback(() => {
    setLoading(true);
    listProducts()
      .then(setProducts)
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const visible = products.filter((p) =>
    p.name.toLowerCase().includes(search.toLowerCase()) ||
    (p.product_code || '').toLowerCase().includes(search.toLowerCase())
  );

  const openNew  = ()  => { setEditing(null);    setModalOpen(true); };
  const openEdit = (p) => { setEditing(p);        setModalOpen(true); };
  const close    = ()  => { setModalOpen(false);  setEditing(null);   };

  const handleToggleActive = async (p) => {
    try {
      await updateProduct(p.id, { is_active: !p.is_active });
      toast.success(`${p.name} ${p.is_active ? 'deactivated' : 'activated'}`);
      refresh();
    } catch {
      toast.error('Unable to update product status.');
    }
  };

  return (
    <div>
      <div className="search-bar">
        <Search size={16} color="var(--color-text-faint)" />
        <input
          placeholder="Search products…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <button className="btn btn-primary btn-block mb-12" onClick={openNew}>
        <Plus size={16} /> Add Product
      </button>

      {loading && <SkeletonRows count={3} />}

      {!loading && visible.length === 0 && (
        <EmptyState
          icon={Package}
          title="No products yet"
          description="Add Paneer, Cream, or any other product you sell."
          action={
            <button className="btn btn-primary" onClick={openNew}>
              <Plus size={16} /> Add Product
            </button>
          }
        />
      )}

      {visible.map((p, i) => (
        <motion.div
          key={p.id}
          className="customer-card"
          style={{ cursor: 'default' }}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.18, delay: Math.min(i * 0.03, 0.25) }}
        >
          <div style={{ minWidth: 0 }}>
            <div className="name" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              {p.name}
              {!p.is_active && (
                <span className="badge badge-pending" style={{ fontSize: '0.65rem' }}>Inactive</span>
              )}
            </div>
            <div className="meta">
              {p.product_code && (
                <span className="customer-code-tag" style={{ marginRight: 6 }}>
                  {p.product_code}
                </span>
              )}
              Unit: {p.unit}
            </div>
          </div>
          <div className="flex-gap">
            <button
              className="btn btn-outline btn-sm"
              onClick={() => openEdit(p)}
              title="Edit"
            >
              <Pencil size={13} />
            </button>
            <button
              className={`btn btn-sm ${p.is_active ? 'btn-danger' : 'btn-neutral'}`}
              onClick={() => handleToggleActive(p)}
              title={p.is_active ? 'Deactivate' : 'Activate'}
              style={{ minWidth: 90 }}
            >
              {p.is_active ? 'Deactivate' : 'Activate'}
            </button>
          </div>
        </motion.div>
      ))}

      <Modal
        open={modalOpen}
        onClose={close}
        title={editing ? 'Edit Product' : 'Add Product'}
      >
        <ProductForm
          initial={editing}
          onSaved={() => { close(); refresh(); }}
        />
      </Modal>
    </div>
  );
}


function ProductForm({ initial, onSaved }) {
  const toast = useToast();

  const [form, setForm] = useState({
    name: initial?.name || '',
    unit: initial?.unit || 'kg',
    notes: initial?.notes || '',
  });
  const [price, setPrice] = useState('');
  const [priceDate, setPriceDate] = useState(todayISO());

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const set = (key, value) => {
    setForm((prev) => ({
      ...prev,
      [key]: value,
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    const name = form.name.trim();
    const unit = form.unit.trim();

    if (!name) {
      setError('Product name is required.');
      return;
    }

    if (!unit) {
      setError('Unit is required.');
      return;
    }

    if (price.trim() !== '' && (!Number.isFinite(Number(price)) || Number(price) < 0)) {
      setError('Enter a valid product price.');
      return;
    }

    const payload = {
      name,
      unit,
      notes: form.notes.trim() || null,
      is_active: true,
    };

    setSaving(true);

    try {
      let savedProduct;
      if (initial?.id) {
        savedProduct = await updateProduct(initial.id, payload);
      } else {
        savedProduct = await createProduct(payload);
      }

      if (price.trim() !== '') {
        await addProductRate(savedProduct.id, {
          price_per_unit: Number(price),
          effective_from: priceDate,
        });
      }

      toast.success(initial?.id ? 'Product updated successfully' : 'Product added successfully');
      await onSaved();

    } catch (err) {
      console.error('Product save error:', err.response?.data || err);

      const message =
        typeof err.response?.data?.detail === 'string'
          ? err.response.data.detail
          : 'Unable to save product. Check backend logs.';

      setError(message);
      toast.error(message);

    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit}>
      {error && (
        <div className="form-error">
          {error}
        </div>
      )}

      <div className="form-group">
        <label>Product Name *</label>
        <input
          className="form-control"
          type="text"
          placeholder="Example: Paneer"
          value={form.name}
          onChange={(e) => set('name', e.target.value)}
          required
        />
      </div>

      <div className="form-group">
        <label>Unit of Measurement *</label>

        <div style={{
          display: 'flex',
          gap: 8,
          flexWrap: 'wrap',
          marginBottom: 8
        }}>
          {UNITS.map((unit) => (
            <button
              key={unit}
              type="button"
              onClick={() => set('unit', unit)}
              style={{
                padding: '5px 14px',
                borderRadius: 20,
                border: '1.5px solid',
                borderColor:
                  form.unit === unit
                    ? 'var(--color-primary)'
                    : 'var(--color-border)',
                background:
                  form.unit === unit
                    ? 'var(--color-primary)'
                    : 'transparent',
                color: form.unit === unit ? '#fff' : 'inherit',
                cursor: 'pointer',
              }}
            >
              {unit}
            </button>
          ))}
        </div>

        <input
          className="form-control"
          value={form.unit}
          onChange={(e) => set('unit', e.target.value)}
          placeholder="Custom unit (packet, bottle, etc.)"
          required
        />
      </div>

      <div className="form-row">
        <div className="form-group">
          <label>{initial ? 'Add new price (optional)' : 'Starting price (optional)'}</label>
          <input
            className="form-control"
            type="number"
            min="0"
            step="0.01"
            inputMode="decimal"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            placeholder="Enter price"
          />
        </div>
        <div className="form-group">
          <label>Price effective from</label>
          <input
            className="form-control"
            type="date"
            value={priceDate}
            onChange={(e) => setPriceDate(e.target.value)}
            disabled={!price.trim()}
          />
        </div>
      </div>
      <div className="form-hint mb-12">
        Price is shared by all customers. Previous sales keep their original price. You can also manage price history in Settings.
      </div>

      <div className="form-group">
        <label>Notes (Optional)</label>
        <textarea
          className="form-control"
          rows={3}
          value={form.notes}
          onChange={(e) => set('notes', e.target.value)}
          placeholder="Additional product information"
        />
      </div>

      <button
        type="submit"
        className="btn btn-primary btn-block"
        disabled={saving}
      >
        {saving
          ? 'Saving...'
          : initial
            ? 'Save Changes'
            : 'Add Product'}
      </button>
    </form>
  );
}

/* ==================================================================== */
/* SALES TAB                                                              */
/* ==================================================================== */

function SalesTab() {
  const toast = useToast();

  /* ── shared data ──────────────────────────────────────────────────── */
  const [products,  setProducts]  = useState([]);
  const [customers, setCustomers] = useState([]);

  useEffect(() => {
    listProducts(true).then(setProducts);
    listCustomers('', true).then(setCustomers);
  }, []);

  /* ── sale form modal ──────────────────────────────────────────────── */
  const [formOpen, setFormOpen] = useState(false);
  const [editSale, setEditSale] = useState(null); // null = new

  /* ── optional history filters ─────────────────────────────────────── */
  const [dateFrom,   setDateFrom]   = useState('');
  const [dateTo,     setDateTo]     = useState('');
  const [filterProd, setFilterProd] = useState('');
  const [searchText, setSearchText] = useState('');
  const [showFilters, setShowFilters] = useState(false);

  const [sales,   setSales]   = useState([]);
  const [loading, setLoading] = useState(true);

  const fetchSales = useCallback(() => {
    setLoading(true);
    listSales({
      date_from: dateFrom || undefined,
      date_to:   dateTo || undefined,
      product_id: filterProd || undefined,
    })
      .then(setSales)
      .finally(() => setLoading(false));
  }, [dateFrom, dateTo, filterProd]);

  useEffect(() => { fetchSales(); }, [fetchSales]);

  const openNew  = ()  => { setEditSale(null);  setFormOpen(true); };
  const openEdit = (s) => { setEditSale(s);     setFormOpen(true); };
  const closeForm = ()  => { setFormOpen(false); setEditSale(null); };

  const handleDelete = async (sale) => {
    if (!confirm(
      `Delete this sale?\n\n` +
      `${sale.product_name}  ${sale.quantity} ${sale.unit}  ` +
      `for ${sale.customer_name}  on ${formatDateShort(sale.sale_date)}\n\n` +
      `This cannot be undone.`
    )) return;
    try {
      await deleteSale(sale.id);
      toast.success('Sale deleted');
      fetchSales();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to delete sale.');
    }
  };

  /* ── visible (client-side text search) ───────────────────────────── */
  const visible = sales.filter((s) => {
    if (!searchText) return true;
    const q = searchText.toLowerCase();
    return (
      (s.customer_name || '').toLowerCase().includes(q) ||
      (s.product_name  || '').toLowerCase().includes(q)
    );
  });

  const totalVisible = visible.reduce((sum, s) => sum + s.total_amount, 0);

  return (
    <div>
      {/* ── Record new sale button ─────────────────────────────────── */}
      <button className="btn btn-primary btn-block mb-12" onClick={openNew}>
        <Plus size={16} /> Record Sale
      </button>

      {/* ── Quick product filters ───────────────────────────────────── */}
      <div className="flex-gap mb-12" style={{ flexWrap: 'wrap' }}>
        <button
          className={`btn btn-sm ${filterProd === '' ? 'btn-primary' : 'btn-outline'}`}
          onClick={() => setFilterProd('')}
        >
          All
        </button>
        {products.map((p) => (
          <button
            key={p.id}
            className={`btn btn-sm ${String(filterProd) === String(p.id) ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setFilterProd(String(p.id))}
          >
            {p.name}
          </button>
        ))}
      </div>

      {/* ── Search and optional filters ─────────────────────────────── */}
      <div className="search-bar mb-12">
        <Search size={15} color="var(--color-text-faint)" />
        <input
          placeholder="Search customer or product…"
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />
      </div>

      <div className="flex-gap mb-12" style={{ alignItems: 'center', justifyContent: 'space-between' }}>
        <span className="text-sm text-muted">
          {filterProd ? products.find((p) => String(p.id) === String(filterProd))?.name || 'Filtered sales' : 'All product sales'}
        </span>
        <button
          className="btn btn-outline btn-sm"
          onClick={() => setShowFilters((value) => !value)}
          type="button"
        >
          {showFilters ? 'Hide filters' : 'Date filter'}
        </button>
      </div>

      {showFilters && (
        <div className="card mb-12">
          <div className="form-row">
            <div className="form-group">
              <label>From date</label>
              <input
                type="date"
                className="form-control"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label>To date</label>
              <input
                type="date"
                className="form-control"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </div>
          </div>
          <button
            className="btn btn-outline btn-sm"
            type="button"
            onClick={() => { setDateFrom(''); setDateTo(''); }}
          >
            Clear dates
          </button>
        </div>
      )}

      {/* ── Summary line ──────────────────────────────────────────── */}
      {!loading && visible.length > 0 && (
        <div className="text-sm text-muted mb-12" style={{ textAlign: 'right' }}>
          {visible.length} sale{visible.length !== 1 ? 's' : ''} ·{' '}
          Total: <strong style={{ color: 'var(--color-primary)' }}>
            {formatCurrency(totalVisible)}
          </strong>
        </div>
      )}

      {/* ── Sales list ────────────────────────────────────────────── */}
      {loading && <SkeletonRows count={4} />}

      {!loading && visible.length === 0 && (
        <EmptyState
          icon={ShoppingCart}
          title="No sales yet"
          description="Your recorded product sales will appear here."
        />
      )}

      {visible.map((s, i) => (
        <motion.div
          key={s.id}
          className="customer-card"
          style={{ cursor: 'default', alignItems: 'flex-start' }}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.15, delay: Math.min(i * 0.02, 0.2) }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="name">
              {s.customer_name}
              {s.product_code && (
                <span className="customer-code-tag" style={{ marginLeft: 8 }}>
                  {s.product_code}
                </span>
              )}
            </div>
            <div className="meta">
              {formatDateShort(s.sale_date)} · {s.product_name} ·{' '}
              {s.quantity} {s.unit} @ ₹{s.price_per_unit}/{s.unit}
            </div>
            {s.remarks && (
              <div className="text-sm text-muted" style={{ marginTop: 2 }}>
                {s.remarks}
              </div>
            )}
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0, display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 6 }}>
            <div className="balance text-success">{formatCurrency(s.total_amount)}</div>
            <span className={s.is_paid ? 'badge badge-success' : 'badge badge-pending'}>{s.is_paid ? 'Paid' : 'Unpaid · Monthly bill'}</span>
            <div className="flex-gap">
              <button
                className="btn btn-outline btn-sm"
                onClick={() => openEdit(s)}
                title="Edit"
              >
                <Pencil size={13} />
              </button>
              <button
                className="btn btn-danger btn-sm"
                onClick={() => handleDelete(s)}
                title="Delete"
              >
                <Trash2 size={13} />
              </button>
            </div>
          </div>
        </motion.div>
      ))}

      {/* ── Sale form modal ────────────────────────────────────────── */}
      <Modal
        open={formOpen}
        onClose={closeForm}
        title={editSale ? 'Edit Sale' : 'Record Sale'}
      >
        <SaleForm
          initial={editSale}
          products={products}
          customers={customers}
          onSaved={() => { closeForm(); fetchSales(); }}
        />
      </Modal>
    </div>
  );
}

/* ==================================================================== */
/* SALE FORM                                                              */
/* ==================================================================== */

function SaleForm({ initial, products, customers, onSaved }) {
  const toast = useToast();
  const isEdit = !!initial;

  /* Build initial product unit from matching product */
  const initialProduct = initial
    ? products.find((p) => p.id === initial.product_id)
    : null;

  const [form, setForm] = useState({
    customer_id:    initial?.customer_id    ?? '',
    product_id:     initial?.product_id     ?? '',
    sale_date:      initial?.sale_date      ?? todayISO(),
    quantity:       initial?.quantity       ?? '',
    unit:           initial?.unit           ?? initialProduct?.unit ?? 'kg',
    price_per_unit: initial?.price_per_unit ?? '',
    is_paid: initial?.is_paid ?? false,
  });

  const [saving, setSaving] = useState(false);
  const [error,  setError]  = useState('');

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  useEffect(() => {
    if (!form.product_id) return;
    if (isEdit && form.sale_date === initial.sale_date) {
      setForm((current) => ({
        ...current,
        price_per_unit: String(initial.price_per_unit),
      }));
      return;
    }
    let active = true;
    getProductEffectiveRate(form.product_id, form.sale_date)
      .then((result) => {
        if (active) setForm((current) => ({
          ...current,
          price_per_unit: result.price_per_unit == null ? '' : String(result.price_per_unit),
        }));
      })
      .catch(() => {
        if (active) setForm((current) => ({ ...current, price_per_unit: '' }));
      });
    return () => { active = false; };
  }, [form.product_id, form.sale_date, isEdit, initial?.sale_date]);

  /* When product changes, update the unit */
  const handleProductChange = (productId) => {
    const p = products.find((pr) => String(pr.id) === String(productId));
    set('product_id', productId);
    if (p) { set('unit', p.unit); set('quantity', ''); }
  };

  /* Auto-calculate total */
  const qty   = parseFloat(form.quantity)       || 0;
  const price = parseFloat(form.price_per_unit) || 0;
  const selectedProduct = products.find((p) => String(p.id) === String(form.product_id));
  const baseUnit = (selectedProduct?.unit || 'kg').toLowerCase();
  const quantityInBaseUnit = baseUnit === 'kg' && form.unit === 'g' ? qty / 1000 : qty;
  const total = Math.round(quantityInBaseUnit * price * 100) / 100;
  const priceConfigured = form.price_per_unit !== '' && Number.isFinite(Number(form.price_per_unit));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    if (!form.customer_id) { setError('Please select a customer.'); return; }
    if (!form.product_id)  { setError('Please select a product.');  return; }
    if (qty <= 0)          { setError('Quantity must be greater than 0.'); return; }
    if (price < 0)         { setError('Price cannot be negative.'); return; }

    const payload = {
      customer_id:    Number(form.customer_id),
      product_id:     Number(form.product_id),
      sale_date:      form.sale_date,
      quantity:       qty,
      unit:           form.unit.trim() || 'kg',
      price_per_unit: price,
      total_amount:   total,
      is_paid:         Boolean(form.is_paid),
    };

    setSaving(true);
    try {
      if (isEdit) {
        await updateSale(initial.id, payload);
        toast.success('Sale updated');
      } else {
        await createSale(payload);
        toast.success('Sale recorded');
      }
      onSaved();
    } catch (err) {
      const msg = err.response?.data?.detail || 'Unable to save sale.';
      setError(msg);
      toast.error(msg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit}>
      {error && <div className="form-error">{error}</div>}

      {/* Date */}
      <div className="form-group">
        <label>Purchase Date *</label>
        <input
          type="date"
          className="form-control"
          value={form.sale_date}
          onChange={(e) => set('sale_date', e.target.value)}
          required
        />
      </div>

      {/* Customer */}
      <div className="form-group">
        <label>Customer *</label>
        <select
          className="form-control"
          value={form.customer_id}
          onChange={(e) => set('customer_id', e.target.value)}
          required
        >
          <option value="">Select customer…</option>
          {customers.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}{c.customer_code ? ` (${c.customer_code})` : ''}
            </option>
          ))}
        </select>
      </div>

      {/* Product */}
      <div className="form-group">
        <label>Product *</label>
        <select
          className="form-control"
          value={form.product_id}
          onChange={(e) => handleProductChange(e.target.value)}
          required
        >
          <option value="">Select product…</option>
          {products.map((p) => (
            <option key={p.id} value={p.id}>{p.name} ({p.unit})</option>
          ))}
        </select>
      </div>

      {/* Quantity and unit */}
      <div className="form-row">
        <div className="form-group">
          <label>Quantity *</label>
          <input type="number" inputMode="decimal" step="0.001" min="0" className="form-control qty-safe-input" style={{ width: '100%', textAlign: 'left' }} placeholder={form.unit === 'g' ? 'e.g. 500' : 'Enter quantity'} value={form.quantity} onChange={(e) => set('quantity', e.target.value)} required />
        </div>
        <div className="form-group">
          <label>Unit</label>
          {baseUnit === 'kg' ? (
            <select className="form-control" value={form.unit} onChange={(e) => set('unit', e.target.value)}>
              <option value="kg">Kilograms (kg)</option>
              <option value="g">Grams (g)</option>
            </select>
          ) : (
            <input className="form-control" value={form.unit} readOnly />
          )}
        </div>
      </div>
      {form.product_id && !priceConfigured && (
        <div className="form-hint" style={{ color: 'var(--color-danger)' }}>
          No price is configured for this product on this date. Add its price in Settings.
        </div>
      )}

      <div className="form-group"><label>Payment Status *</label><button type="button" className={form.is_paid ? 'btn btn-primary' : 'btn btn-outline'} onClick={() => set('is_paid', true)}>Paid now</button><button type="button" className={!form.is_paid ? 'btn btn-primary' : 'btn btn-outline'} onClick={() => set('is_paid', false)}>Not paid — add to monthly bill</button><div className="form-hint">{form.is_paid ? 'Paid; excluded from monthly amount due.' : 'Unpaid; included in monthly bill.'}</div></div>

      {/* Auto-calculated total */}
      <div
        className="card mb-12"
        style={{
          background: 'var(--color-primary-light)',
          border: '1px solid var(--color-primary-soft)',
          padding: '12px 16px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="text-sm" style={{ color: 'var(--color-primary-dark)', fontWeight: 600 }}>
            Total Amount
          </span>
          <span style={{ fontSize: '1.2rem', fontWeight: 800, color: 'var(--color-primary-dark)' }}>
            {formatCurrency(total)}
          </span>
        </div>
        {qty > 0 && price > 0 && (
          <div className="text-sm" style={{ color: 'var(--color-text-muted)', marginTop: 4 }}>
            {qty} {form.unit} × ₹{price}/{form.unit} = {formatCurrency(total)}
          </div>
        )}
      </div>

      <button type="submit" className="btn btn-primary btn-block" disabled={saving || (!isEdit && !priceConfigured)}>
        {saving ? 'Saving…' : isEdit ? 'Save Changes' : 'Record Sale'}
      </button>
    </form>
  );
}
