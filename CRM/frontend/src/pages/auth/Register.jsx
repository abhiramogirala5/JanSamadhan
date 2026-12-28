import { tr } from '../../translate';
import { LANG_OPTIONS } from '../../languages';
import { useLanguage } from '../../context/LanguageContext';
import useLocationDetection from '../../hooks/useLocationDetection';
import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import useAuthStore from '../../store/authStore';
import { useTranslation } from 'react-i18next';
import { LocationSelector } from '../../components/common';

export default function Register() {
  const { t } = useTranslation();
  const { activeLang, setActiveLang } = useLanguage();
  const [step, setStep] = useState(1);
  const [loading, setLoading] = useState(false);


  const [form, setForm] = useState({
    full_name: '', email: '', phone: '', password: '', confirm_password: '',
    state_id: '', district_id: '', taluka_id: '', mandal_id: '',
    address: '', pincode: '', preferred_language: activeLang.split('-')[0]
  });

  const { login } = useAuthStore();
  const navigate = useNavigate();

  const set = (key, val) => changeLocation({ [key]: val });

  const { getGPS: getGPSLocation, gettingGPS, changeLocation } = useLocationDetection(setForm);

  const validateStep1 = () => {
    if (!form.full_name.trim()) { toast.error(tr("Full name is required")); return false; }
    if (!form.email.trim()) { toast.error(tr("Email is required")); return false; }
    if (!form.phone.trim()) { toast.error(tr("Phone number is required")); return false; }
    if (form.phone.length !== 10) { toast.error(tr("Phone number must be exactly 10 digits")); return false; }
    if (form.password.length < 6) { toast.error(tr("Password must be at least 6 characters")); return false; }
    if (form.password !== form.confirm_password) { toast.error(tr("Passwords do not match")); return false; }
    return true;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.state_id && !form.address && !form.pincode) {
      toast.error(tr("Please select your state or use GPS to detect your location")); return;
    }
    setLoading(true);
    try {
      const { authAPI } = await import('../../services/api');
      await authAPI.register({
        full_name: form.full_name, email: form.email,
        phone: form.phone, password: form.password,
        state_id: form.state_id || null, district_id: form.district_id || null,
        corporation_id: form.corporation_id || null, municipality_id: form.municipality_id || null, gram_panchayat_id: form.gram_panchayat_id || null,
        taluka_id: form.taluka_id || null, mandal_id: form.mandal_id || null,
        address: form.address, pincode: form.pincode,
        preferred_language: form.preferred_language
      });
      toast.success(tr("Registration successful! Welcome to JanSamadhan"));
      await login(form.email, form.password);
      navigate('/dashboard');
    } catch (err) {
      toast.error(err.message || 'Registration failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{
      minHeight: '100vh', background: 'var(--bg)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16
    }}>
      <div style={{ background: 'var(--surface)', borderRadius: 'var(--radius-lg)', width: '100%', maxWidth: 520, boxShadow: 'var(--shadow-lg)', overflow: 'hidden' }}>
        {/* Header */}
        <div style={{ background: 'var(--secondary)', padding: '20px 28px', color: 'white' }}>
          <div style={{ fontFamily: 'var(--font-heading)', fontSize: '1.4rem', fontWeight: 800, color: '#FFD54F' }}>
            {tr("JanSamadhan — Citizen Registration")}
          </div>
          <div style={{ color: 'rgba(255,255,255,0.7)', fontSize: '0.82rem', marginTop: 4 }}>
            {tr("Register to file and track civic complaints")}
          </div>
        </div>

        {/* Step indicator */}
        <div style={{ padding: '20px 28px 0' }}>
          <div className="steps">
            {['Personal Info', 'Location', 'Language'].map((label, i) => (
              <React.Fragment key={i}>
                <div className={`step ${step === i+1 ? 'active' : step > i+1 ? 'completed' : ''}`}>
                  <div className="step-number">{step > i+1 ? '✓' : i+1}</div>
                  <span style={{ fontSize: '0.8rem', fontWeight: 600, color: step === i+1 ? 'var(--primary)' : 'var(--text-muted)' }}>{tr(label)}</span>
                </div>
                {i < 2 && <div className={`step-line ${step > i+1 ? 'completed' : ''}`} />}
              </React.Fragment>
            ))}
          </div>
        </div>

        <form onSubmit={handleSubmit} style={{ padding: '16px 28px 28px' }}>
          {/* Step 1: Personal Info */}
          {step === 1 && (
            <div>
              <div className="form-group">
                <label className="form-label">{tr("Full Name")} <span className="required">*</span></label>
                <input className="form-control" placeholder={tr("As per Aadhaar / ID")} value={form.full_name} onChange={e => set('full_name', e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">{tr("Email Address")} <span className="required">*</span></label>
                <input type="email" className="form-control" placeholder={tr("your@email.com")} value={form.email} onChange={e => set('email', e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">{tr("Mobile Number")} <span className="required">*</span></label>
                <input type="tel" className="form-control" placeholder={tr("10-digit mobile number")} value={form.phone}
                  onChange={e => { const v = e.target.value.replace(/\D/g, '').slice(0, 10); set('phone', v); }}
                  maxLength="10" pattern="[0-9]{10}" required />
                {form.phone && form.phone.length !== 10 && (
                  <p className="form-hint" style={{ color: 'var(--danger)' }}>{tr("Must be exactly 10 digits (")}{form.phone.length}/10)</p>
                )}
              </div>
              <div className="grid-2">
                <div className="form-group">
                  <label className="form-label">{tr("Password")} <span className="required">*</span></label>
                  <input type="password" className="form-control" placeholder={tr("Min 6 characters")} value={form.password} onChange={e => set('password', e.target.value)} required />
                </div>
                <div className="form-group">
                  <label className="form-label">{tr("Confirm Password")} <span className="required">*</span></label>
                  <input type="password" className="form-control" placeholder={tr("Repeat password")} value={form.confirm_password} onChange={e => set('confirm_password', e.target.value)} required />
                </div>
              </div>
              <button type="button" className="btn btn-primary w-full" onClick={() => validateStep1() && setStep(2)}>
                {tr("Next: Location →")}
              </button>
            </div>
          )}

          {/* Step 2: Location */}
          {step === 2 && (
            <div>
              {/* GPS Button */}
              <button type="button" onClick={getGPSLocation} disabled={gettingGPS}
                style={{
                  width: '100%', marginBottom: 16, padding: '12px',
                  background: 'var(--secondary)', color: 'white', border: 'none',
                  borderRadius: 'var(--radius)', fontWeight: 700, fontSize: '0.9rem',
                  cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10
                }}>
                {gettingGPS
                  ? <><div className="loading-spinner" style={{ width: 16, height: 16, borderWidth: 2, borderTopColor: 'white' }} /> {tr("Detecting location...")}</>
                  : tr("Use My Current Location (Auto-fill Address)")
                }
              </button>
              <div style={{ textAlign: 'center', margin: '0 0 14px', color: 'var(--text-muted)', fontSize: '0.82rem' }}>
                {tr("— or select manually below —")}
              </div>
              <LocationSelector value={form} onChange={changeLocation} required />
              <div className="form-group">
                <label className="form-label">{tr("Address / Locality")}</label>
                <input className="form-control" placeholder={tr("House no, Street, Area")} maxLength={50} value={form.address} onChange={e => set('address', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">{tr("Pincode")}</label>
                <input className="form-control" placeholder={tr("6-digit pincode")} maxLength="6" value={form.pincode} onChange={e => set('pincode', e.target.value)} />
              </div>
              <div style={{ display: 'flex', gap: 10 }}>
                <button type="button" className="btn btn-ghost w-full" onClick={() => setStep(1)}>{tr("← Back")}</button>
                <button type="button" className="btn btn-primary w-full" disabled={gettingGPS} onClick={() => setStep(3)}>{tr("Next →")}</button>
              </div>
            </div>
          )}

          {/* Step 3: Language & Submit */}
          {step === 3 && (
            <div>
              <div className="form-group">
                <label className="form-label">{t('register.pref_lang', 'Preferred Language')}</label>
                <select className="form-control" value={form.preferred_language} onChange={e => { set('preferred_language', e.target.value); setActiveLang(e.target.value); }}>
                  {LANG_OPTIONS.map(l => <option key={l.code} value={l.code}>{l.full}</option>)}
                </select>

              </div>

              {/* Summary */}
              <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 'var(--radius)', padding: '14px 16px', marginBottom: 16, fontSize: '0.85rem' }}>
                <div style={{ fontWeight: 700, marginBottom: 8 }}>{tr("Registration Summary")}</div>
                <div>{tr("Name:")} {form.full_name}</div>
                <div>{tr("Email:")} {form.email}</div>
                <div>{tr("Phone:")} {form.phone}</div>
                {form.state_id && <div>{tr("Location:")} {form.state_name}</div>}
              </div>

              <div style={{ display: 'flex', gap: 10 }}>
                <button type="button" className="btn btn-ghost w-full" onClick={() => setStep(2)}>{tr("← Back")}</button>
                <button type="submit" className="btn btn-primary w-full" disabled={loading}>
                  {loading ? (
                    <><div className="loading-spinner" style={{ width: 16, height: 16, borderWidth: 2 }} /> {tr("Registering...")}</>
                  ) : tr("Register")}
                </button>
              </div>
            </div>
          )}

          <p style={{ textAlign: 'center', marginTop: 16, fontSize: '0.85rem', color: 'var(--text-muted)' }}>
            {tr("Already registered?")}{' '}
            <Link to="/login" style={{ color: 'var(--primary)', fontWeight: 700, textDecoration: 'none' }}>{tr("Login here")}</Link>
          </p>
        </form>
      </div>
    </div>
  );
}
