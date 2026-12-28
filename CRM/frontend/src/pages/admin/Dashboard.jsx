import { dateLocale, categoryLabel, tr, useLocale } from '../../translate';
import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Bar, Line } from 'react-chartjs-2';
import { Chart as ChartJS, CategoryScale, LinearScale, BarElement, LineElement, PointElement, Title, Tooltip, Legend } from 'chart.js';
import { complaintsAPI, adminAPI } from '../../services/api';

ChartJS.register(CategoryScale, LinearScale, BarElement, LineElement, PointElement, Title, Tooltip, Legend);

export default function AdminDashboard() {
  useLocale();
  const [stats, setStats] = useState(null);
  const [dashboardData, setDashboardData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([adminAPI.getStats(), complaintsAPI.getDashboard()])
      .then(([sysStats, dashboard]) => {
        setStats(sysStats);
        setDashboardData(dashboard);
      })
      .catch(() => setFailed(true))
      .finally(() => setLoading(false));
  }, []);

  if (failed) return <div role="alert">{tr("Unable to load dashboard")} <button onClick={() => window.location.reload()}>{tr("Retry")}</button></div>;

  const barData = dashboardData?.byCategory ? {
    labels: dashboardData.byCategory.slice(0, 8).map(c => categoryLabel(c.category)),
    datasets: [{
      label: tr("Complaints"),
      data: dashboardData.byCategory.slice(0, 8).map(c => c.count),
      backgroundColor: ['#E65100','#1A237E','#1B5E20','#880E4F','#E65100','#004D40','#BF360C','#0D47A1'],
      borderRadius: 6
    }]
  } : null;

  const lineData = dashboardData?.monthlyTrends ? {
    labels: dashboardData.monthlyTrends.map(m => {
      const d = new Date(m.month + '-01');
      return d.toLocaleString(dateLocale(), { month: 'short', year: '2-digit' });
    }),
    datasets: [{
      label: tr("Complaints Filed"),
      data: dashboardData.monthlyTrends.map(m => m.count),
      borderColor: 'var(--primary)',
      backgroundColor: 'rgba(230,81,0,0.1)',
      tension: 0.4, fill: true, pointRadius: 5
    }]
  } : null;

  const chartOptions = {
    responsive: true,
    plugins: { legend: { display: false } },
    scales: { y: { beginAtZero: true, grid: { color: '#E0E3EF' } }, x: { grid: { display: false } } }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">{tr("Admin Dashboard")}</h1>
          <p className="page-subtitle">{tr("System-wide overview and management")}</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Link to="/admin/users" className="btn btn-outline btn-sm">{tr("Manage Users")}</Link>
          <Link to="/admin/complaints" className="btn btn-primary btn-sm">{tr("All Complaints")}</Link>
        </div>
      </div>

      {/* System stats */}
      <div className="grid-4" style={{ marginBottom: 24 }}>
        {[
          { label: tr("Registered Citizens"), value: stats?.citizens || 0, bg: 'var(--secondary-light)', color: 'var(--secondary)' },
          { label: tr("Dept Officers"), value: stats?.officers || 0, bg: 'var(--accent-light)', color: 'var(--accent)' },
          { label: tr("Total Complaints"), value: stats?.totalComplaints || 0, bg: 'var(--warning-bg)', color: 'var(--warning)' },
          { label: tr("Resolved"), value: stats?.resolved || 0, bg: 'var(--success-bg)', color: 'var(--success)' },
        ].map(s => (
          <div key={s.label} className="stat-card">
            <div className="stat-info">
              <div className="stat-value" style={{ color: s.color }}>{s.value}</div>
              <div className="stat-label">{s.label}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Complaint stats */}
      <div className="grid-4" style={{ marginBottom: 24 }}>
        {[
          { label: tr("Pending"), value: dashboardData?.stats?.pending || 0, bg: 'var(--warning-bg)', color: 'var(--warning)' },
          { label: tr("In Progress"), value: dashboardData?.stats?.inProgress || 0, bg: 'var(--info-bg)', color: 'var(--info)' },
          { label: tr("Escalated"), value: dashboardData?.stats?.escalated || 0, bg: '#FCE4EC', color: '#C2185B' },
          { label: tr("Resolution Rate"), value: `${dashboardData?.stats?.resolutionRate || 0}%`, bg: 'var(--success-bg)', color: 'var(--success)' },
        ].map(s => (
          <div key={s.label} className="stat-card">
            <div className="stat-info">
              <div className="stat-value" style={{ color: s.color }}>{s.value}</div>
              <div className="stat-label">{s.label}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Charts */}
      <div className="grid-2" style={{ marginBottom: 24 }}>
        <div className="card">
          <h2 className="card-title" style={{ marginBottom: 16 }}>{tr("Complaints by Category")}</h2>
          {barData ? (
            <div style={{ overflowX: 'auto' }}>
              <Bar data={barData} options={{ ...chartOptions, plugins: { ...chartOptions.plugins, title: { display: false } } }} height={200} />
            </div>
          ) : (
            <div className="skeleton" style={{ height: 200 }} />
          )}
        </div>
        <div className="card">
          <h2 className="card-title" style={{ marginBottom: 16 }}>{tr("Monthly Trends")}</h2>
          {lineData ? (
            <div style={{ overflowX: 'auto' }}>
              <Line data={lineData} options={chartOptions} height={200} />
            </div>
          ) : (
            <div className="skeleton" style={{ height: 200 }} />
          )}
        </div>
      </div>

      {/* Quick admin actions */}
      <div className="card">
        <h2 className="card-title" style={{ marginBottom: 16 }}>{tr("Quick Actions")}</h2>
        <div className="grid-3">
          {[
            { to: '/admin/users', label: tr("Manage Users"), desc: tr("Add officers, manage accounts"), color: 'var(--secondary)' },
            { to: '/admin/complaints', label: tr("All Complaints"), desc: tr("View and manage all complaints"), color: 'var(--primary)' },
            { to: '/leaderboard', label: tr("Leaderboard"), desc: tr("View citizen & officer rankings"), color: 'var(--accent)' },
            { to: '/map', label: tr("Hotspot Map"), desc: tr("Identify problem areas geographically"), color: '#880E4F' },
          ].map(a => (
            <Link key={a.to} to={a.to} style={{ textDecoration: 'none' }}>
              <div style={{
                border: '1px solid var(--border)', borderRadius: 'var(--radius)',
                padding: '16px', display: 'flex', alignItems: 'center', gap: 12,
                transition: 'all 0.2s', background: 'var(--surface)', cursor: 'pointer'
              }}
                onMouseOver={e => { e.currentTarget.style.borderColor = a.color; e.currentTarget.style.transform = 'translateY(-2px)'; }}
                onMouseOut={e => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.transform = 'none'; }}
              >
                <div>
                  <div style={{ fontWeight: 700, fontSize: '0.9rem' }}>{a.label}</div>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{a.desc}</div>
                </div>
              </div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
