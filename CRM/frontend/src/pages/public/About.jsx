import { tr, useLocale } from '../../translate';
import React from 'react';
import { Link } from 'react-router-dom';
import Navbar from '../../components/common/Navbar';

export default function About() {
  useLocale();
  return (
    <div>
      <Navbar />
      <div id="main-content" tabIndex="-1" style={{ marginTop: 100, outline: 'none' }}>
        <div style={{ maxWidth: 800, margin: '0 auto', padding: '40px 24px' }}>

          {/* Breadcrumb */}
          <nav aria-label={tr("Breadcrumb")} style={{ marginBottom: 24 }}>
            <ol style={{ display: 'flex', gap: 6, listStyle: 'none', fontSize: '0.82rem', color: 'var(--text-muted)', flexWrap: 'wrap', padding: 0, margin: 0 }}>
              <li><Link to="/" style={{ color: 'var(--primary)', textDecoration: 'none' }}>{tr("Home")}</Link></li>
              <li><span style={{ opacity: 0.5 }}>/</span></li>
              <li><span aria-current="page">{tr("About Us")}</span></li>
            </ol>
          </nav>

          <h1 style={{ fontFamily: 'var(--font-heading)', fontSize: '2rem', fontWeight: 800, color: 'var(--secondary)', marginBottom: 8 }}>
            {tr("About JanSamadhan")}
          </h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.95rem', marginBottom: 32 }}>
            <span lang="hi">जन समाधान</span> {tr("— A Smart Citizen Grievance Portal by the Government of India")}
          </p>

          {/* About section */}
          <div className="card" style={{ marginBottom: 20 }}>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.2rem', fontWeight: 700, marginBottom: 12, color: 'var(--secondary)' }}>
              {tr("Our Mandate")}
            </h2>
            <p style={{ color: 'var(--text-secondary)', lineHeight: 1.8, fontSize: '0.95rem' }}>
              {tr("JanSamadhan is the official digital grievance redressal platform of the Government of India. Our mission is to bridge the gap between citizens and government, ensuring every civic complaint is heard, tracked, and resolved transparently.")}
            </p>
            <p style={{ color: 'var(--text-secondary)', lineHeight: 1.8, fontSize: '0.95rem', marginTop: 12 }}>
              {tr("Built on principles of transparency, accountability, and citizen empowerment, JanSamadhan uses AI-powered routing to direct complaints to the correct department, reducing resolution time and improving government accountability.")}
            </p>
          </div>

          {/* Owning department */}
          <div className="card" style={{ marginBottom: 20 }}>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.2rem', fontWeight: 700, marginBottom: 12, color: 'var(--secondary)' }}>
              {tr("Owning Department")}
            </h2>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: '0.9rem', marginBottom: 4 }}>{tr("Department of Urban Development")}</div>
                <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem', lineHeight: 1.6 }}>
                  {tr("Government of Telangana")}<br />
                  {tr("Secretariat, Hyderabad — 500022")}
                </div>
              </div>
              <div>
                <div style={{ fontWeight: 700, fontSize: '0.9rem', marginBottom: 4 }}>{tr("Implemented By")}</div>
                <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem', lineHeight: 1.6 }}>
                  {tr("National Informatics Centre (NIC)")}<br />
                  {tr("Ministry of Electronics & IT")}<br />
                  {tr("Government of India")}
                </div>
              </div>
            </div>
          </div>

          {/* Grievance officer */}
          <div className="card" style={{ marginBottom: 20, border: '2px solid var(--primary-border)', background: 'var(--primary-light)' }}>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.1rem', fontWeight: 700, marginBottom: 12, color: 'var(--primary)' }}>
              {tr("Designated Grievance Officer (GIGW Required)")}
            </h2>
            <div style={{ fontSize: '0.9rem', lineHeight: 1.8, color: 'var(--text-secondary)' }}>
              <strong>{tr("Name:")}</strong> {tr("Sh. Rajesh Kumar, IAS")}<br />
              <strong>{tr("Designation:")}</strong> {tr("Principal Secretary, Urban Development")}<br />
              <strong>{tr("Email:")}</strong> <a href="mailto:grievance@jansamadhan.gov.in" style={{ color: 'var(--primary)' }}>grievance@jansamadhan.gov.in</a><br />
              <strong>{tr("Phone:")}</strong> {tr("040-XXXX-XXXX (Mon–Fri, 9 AM – 5 PM)")}
            </div>
          </div>

          {/* Contact */}
          <div className="card" style={{ marginBottom: 20 }}>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.1rem', fontWeight: 700, marginBottom: 12, color: 'var(--secondary)' }}>
              {tr("Contact Us")}
            </h2>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, fontSize: '0.9rem', color: 'var(--text-secondary)', lineHeight: 1.8 }}>
              <div>
                <strong>{tr("Helpline:")}</strong> {tr("1800-XXX-XXXX (Toll Free)")}<br />
                <strong>{tr("Email:")}</strong> <a href="mailto:support@jansamadhan.gov.in" style={{ color: 'var(--primary)' }}>support@jansamadhan.gov.in</a><br />
                <strong>{tr("Hours:")}</strong> {tr("Mon–Sat, 9 AM – 6 PM")}
              </div>
              <div>
                <strong>{tr("Postal Address:")}</strong><br />
                {tr("JanSamadhan Help Desk")}<br />
                {tr("Secretariat, Hyderabad")}<br />
                {tr("Hyderabad — 500022")}
              </div>
            </div>
          </div>

          {/* Links */}
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 24 }}>
            <Link to="/privacy" className="btn btn-outline">{tr("Privacy Policy")}</Link>
            <Link to="/terms" className="btn btn-ghost">{tr("Terms of Use")}</Link>
            <Link to="/" className="btn btn-ghost back-button">{tr("Back to Home")}</Link>
          </div>
        </div>
      </div>
    </div>
  );
}
