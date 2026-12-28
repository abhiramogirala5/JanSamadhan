import { categoryLabel, tr, useLocale } from '../../translate';
import { LANG_CODES, LANG_LABELS, CATEGORIES } from '../../languages';
import useLocationDetection from '../../hooks/useLocationDetection';
import { readPhotos } from '../../services/photos';
import React, { useState, useRef, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { complaintsAPI, nlpAPI, locationAPI } from '../../services/api';
import { LocationSelector } from '../../components/common';
import SpeakButton from '../../components/ui/SpeakButton';
import { buildFieldPrompt, buildDescriptionReadout, buildClassificationReadout } from '../../hooks/useTextToSpeech';
import { useLanguage } from '../../context/LanguageContext';
import useAuthStore from '../../store/authStore';

import { mapIcon } from '../../services/mapIcon';

function InteractiveLocationPicker({ form, pin }) {
  useLocale();
  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const markerRef = useRef(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const searchTimeoutRef = useRef(null);

  const coords = (form.latitude && form.longitude && !isNaN(parseFloat(form.latitude)) && !isNaN(parseFloat(form.longitude)))
    ? [parseFloat(form.latitude), parseFloat(form.longitude)]
    : [17.53, 78.37]; // Default to Hyderabad / Bachupally area

  const handleSearchResultSelect = async (result) => {
    const lat = parseFloat(result.lat);
    const lon = parseFloat(result.lon);
    setSearchResults([]);
    setSearchQuery(result.display_name.split(',').slice(0, 2).join(', '));

    pin(lat, lon, result.display_name);
  };

  const searchId = useRef(0);
  useEffect(() => () => { clearTimeout(searchTimeoutRef.current); searchId.current++; }, []);
  const handleSearchChange = (val) => {
    const id = ++searchId.current;
    setSearchQuery(val);
    setSearchResults([]);
    if (searchTimeoutRef.current) clearTimeout(searchTimeoutRef.current);
    if (!val || val.trim().length < 3) {
      setSearchResults([]);
      setSearching(false);
      return;
    }
    setSearching(true);
    searchTimeoutRef.current = setTimeout(async () => {
      try {
        const res = await fetch(`https://nominatim.openstreetmap.org/search?format=json&countrycodes=in&q=${encodeURIComponent(val)}&addressdetails=1&limit=5`);
        const data = await res.json();
        if (!res.ok) throw new Error();
        if (id === searchId.current) {
          setSearchResults(data || []);
          if (!data?.length) toast(tr('No matching location found'));
        }
      } catch (err) {
        if (id === searchId.current) toast.error(tr("Location search failed. Try again or place the pin manually."));
      } finally {
        if (id === searchId.current) setSearching(false);
      }
    }, 350);
  };

  useEffect(() => {
    if (!mapContainerRef.current) return;

    if (mapInstanceRef.current) {
      try { mapInstanceRef.current.remove(); } catch (e) {}
      mapInstanceRef.current = null;
    }

    try {
      const initialZoom = (form.latitude && form.longitude) ? 15 : 12;
      const map = L.map(mapContainerRef.current, { scrollWheelZoom: false, zoomAnimation: false }).setView(coords, initialZoom);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap contributors'
      }).addTo(map);

      const marker = L.marker(coords, { draggable: true, icon: mapIcon }).addTo(map);


      marker.on('dragend', (e) => {
        const { lat, lng } = e.target.getLatLng();
        pin(lat, lng);
      });

      map.on('click', (e) => {
        const { lat, lng } = e.latlng;
        marker.setLatLng([lat, lng]);
        pin(lat, lng);
      });

      mapInstanceRef.current = map;
      markerRef.current = marker;
    } catch (err) {
      console.warn('[Map init error]', err);
    }

    return () => {
      if (mapInstanceRef.current) {
        try { mapInstanceRef.current.stop().remove(); } catch (e) {}
        mapInstanceRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (form.latitude && form.longitude && mapInstanceRef.current && markerRef.current) {
      const lat = parseFloat(form.latitude);
      const lon = parseFloat(form.longitude);
      if (!isNaN(lat) && !isNaN(lon)) {
        markerRef.current.setLatLng([lat, lon]);
        mapInstanceRef.current.setView([lat, lon], 16, { animate: false });
      }
    }
  }, [form.latitude, form.longitude]);

  return (
    <div style={{ marginBottom: 18 }}>
      {/* Search Bar with autocomplete */}
      <div style={{ position: 'relative', marginBottom: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', position: 'relative' }}>
          <span style={{ position: 'absolute', left: 12, color: 'var(--text-muted)', fontSize: '1rem', pointerEvents: 'none' }}>🔍</span>
          <input
            type="text"
            className="form-control"
            style={{ paddingLeft: 38, paddingRight: searching ? 40 : 12, height: 44, borderRadius: 8, fontSize: '0.9rem' }}
            placeholder={tr("Search your area, colony, or landmark (e.g. Bachupally, Miyapur, Kompally...)")}
            value={searchQuery}
            onChange={e => handleSearchChange(e.target.value)}
          />
          {searching && (
            <div style={{ position: 'absolute', right: 12 }}>
              <div className="loading-spinner" style={{ width: 16, height: 16, borderWidth: 2 }} />
            </div>
          )}
        </div>

        {/* Autocomplete Dropdown */}
        {searchResults.length > 0 && (
          <div style={{
            position: 'absolute', top: '100%', left: 0, right: 0, zIndex: 1000,
            background: 'white', border: '1px solid var(--border)', borderRadius: 8,
            boxShadow: '0 8px 24px rgba(0,0,0,0.15)', marginTop: 4, maxHeight: 220, overflowY: 'auto'
          }}>
            {searchResults.map((item, idx) => (
              <div
                key={item.place_id || idx}
                onClick={() => handleSearchResultSelect(item)}
                style={{
                  padding: '10px 14px', borderBottom: '1px solid #f0f0f0', cursor: 'pointer',
                  fontSize: '0.85rem', display: 'flex', alignItems: 'flex-start', gap: 8,
                  transition: 'background 0.15s'
                }}
                onMouseEnter={e => e.currentTarget.style.background = '#F0F4F8'}
                onMouseLeave={e => e.currentTarget.style.background = 'white'}
              >
                <span style={{ fontSize: '1rem', marginTop: 2 }}>📍</span>
                <div>
                  <div style={{ fontWeight: 600, color: 'var(--text-dark)' }}>
                    {item.display_name.split(',')[0]}
                  </div>
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.75rem', lineHeight: 1.3 }}>
                    {item.display_name.split(',').slice(1).join(',')}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Interactive Map */}
      <div style={{ position: 'relative', borderRadius: 10, overflow: 'hidden', border: '1px solid var(--border)', boxShadow: '0 2px 8px rgba(0,0,0,0.05)' }}>
        <div ref={mapContainerRef} style={{ height: 230, width: '100%', zIndex: 1 }} />
        <div style={{
          position: 'absolute', bottom: 8, left: 8, right: 8, zIndex: 500,
          background: 'rgba(255, 255, 255, 0.95)', backdropFilter: 'blur(4px)',
          padding: '6px 12px', borderRadius: 6, fontSize: '0.75rem', color: '#333',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          border: '1px solid rgba(0,0,0,0.08)'
        }}>
          <span>📍 <strong>{tr("Tip:")}</strong> {tr("Drag the pin or click anywhere on the map to place it.")}</span>
          {form.latitude && (
            <span style={{ color: '#2E7D32', fontWeight: 600 }}>
              {parseFloat(form.latitude).toFixed(4)}, {parseFloat(form.longitude).toFixed(4)}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

const DEPT_COLORS = {
  PWD: '#E65100', HMWSSB: '#0277BD', TGSPDCL: '#F9A825',
  SSWM: '#558B2F', PRD: '#2E7D32', HFW: '#C62828',
  EDU: '#283593', POL: '#37474F', GHMC: '#6A1B9A',
  REV: '#BF360C', RTA: '#00695C'
};

export default function FileComplaint() {
  useLocale();
  const navigate = useNavigate();
  const fileInputRef = useRef();
  const [step, setStep] = useState(1);
  const [loading, setLoading] = useState(false);

  const [isRecording, setIsRecording] = useState(false);
  const [recognition, setRecognition] = useState(null);
  const [preview, setNlpResult] = useState(null);
  const [nlpLoading, setNlpLoading] = useState(false);
  const [imageAnalysisResult, setImageAnalysisResult] = useState(null);
  const [imageAnalysisLoading, setImageAnalysisLoading] = useState(false);
  const { activeLang, setActiveLang: setSelectedLang } = useLanguage();
  const selectedLang = activeLang.split('-')[0];
  const { user } = useAuthStore();

  const DEFAULT_FORM = {
    title: '', description: '', audio_transcript: '',
    latitude: '', longitude: '', address: user?.address || '', landmark: '', pincode: user?.pincode || '',
    state_id: user?.state_id || '', district_id: user?.district_id || '', corporation_id: '', municipality_id: '',
    taluka_id: user?.taluka_id || '', mandal_id: user?.mandal_id || '', gram_panchayat_id: '',
    is_public: true, is_anonymous: false, images: []
  };

  // Restore draft or start fresh
  const [form, setForm] = useState(() => {
    try {
      const saved = localStorage.getItem('complaint_draft_' + user.id);
      if (saved) {
        // Defer toast to after first render
        return JSON.parse(saved);
      }
    } catch {}
    return DEFAULT_FORM;
  });

  // Voice recognition support check
  const voiceSupported = !!(window.SpeechRecognition || window.webkitSpeechRecognition);

  // Auto-save draft to localStorage on every form change
  useEffect(() => {
    // Don't save if form is empty
    const hasContent = form.title || form.description || form.audio_transcript;
    if (hasContent) {
      try { localStorage.setItem('complaint_draft_' + user.id, JSON.stringify(form)); }
      catch { try { localStorage.setItem('complaint_draft_' + user.id, JSON.stringify({ ...form, images: [] })); } catch { /* storage unavailable */ } }
    }
  }, [form]);

  // Notify user if draft was restored
  useEffect(() => {
    try {
      const saved = localStorage.getItem('complaint_draft_' + user.id);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed.title || parsed.description) {
          toast(tr("Draft restored. Your previous progress has been saved."), { icon: 'restore' });
        }
      }
    } catch {}
  }, []); // Only on mount

  // ── Voice Recognition Setup ──────────────────────────────────────
  useEffect(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
      const rec = new SpeechRecognition();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = LANG_CODES[selectedLang] || 'en-IN';

      rec.onresult = (e) => {
        let transcript = '';
        for (let i = 0; i < e.results.length; i++) {
          transcript += e.results[i][0].transcript;
        }
        setForm(prev => ({ ...prev, description: transcript }));
      };

      rec.onerror = (e) => {
        if (e.error === 'not-allowed') toast.error(tr("Microphone permission denied. Please allow microphone access."));
        else if (e.error === 'no-speech') toast(tr("No speech detected. Please speak clearly."));
        setIsRecording(false);
      };

      rec.onend = () => setIsRecording(false);
      setRecognition(rec);
      return () => { rec.onresult = null; rec.abort(); };
    }
  }, [selectedLang]);

  const toggleVoice = () => {
    if (!recognition) {
      toast.error(tr("Voice input is not supported in your browser. Please use Chrome or Edge."));
      return;
    }
    if (isRecording) {
      recognition.stop();
      setIsRecording(false);
      toast(tr("Voice recording stopped ✓"));
    } else {
      recognition.lang = LANG_CODES[selectedLang] || 'en-IN';
      try { recognition.start(); } catch { return; }
      setIsRecording(true);
      toast(tr("🎤 Listening... Speak your complaint now"), { duration: 3000 });
    }
  };

  // ── Live NLP Preview ─────────────────────────────────────────────
  useEffect(() => {
    const text = form.description.trim();
    setNlpResult(null);
    setNlpLoading(text.length >= 3);
    if (text.length < 3) return;

    // Speech and typing both update the description. Only the latest edit
    // may update the preview, even when a slower request finishes last.
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const result = await nlpAPI.preview(`${form.title} ${text}`.trim(), form.state_id || user?.state_id, form.manual_category);
        if (active) setNlpResult(result);
      } catch { /* Preview is optional. Submission runs classification again. */ }
      finally { if (active) setNlpLoading(false); }
    }, 250);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [form.description, form.title, form.manual_category, form.state_id, user?.state_id]);

  const [readingPhotos, setReadingPhotos] = useState(false);
  const replaceIndex = useRef(null);
  const [retry, setRetry] = useState(0);
  const photoText = [...new Set([form.title, form.description, form.audio_transcript].filter(Boolean).map(t => t.trim()))].join(' ').trim();
  const nlpResult = preview;
  const category = nlpResult?.category;

  useEffect(() => {
    setImageAnalysisResult(null);
    setImageAnalysisLoading(false);
    if (!form.images.length || !photoText || !category) return;
    const controller = new AbortController();
    setImageAnalysisLoading(true);
    Promise.all(form.images.map(async (image, index) => {
      try {
        const result = await complaintsAPI.analyzeImage({ image, category, description: photoText }, controller.signal);
        return { ...result, index };
      } catch (err) {
        return { status: 'ERROR', index, error: err.message };
      }
    })).then(results => {
      if (controller.signal.aborted) return;
      setImageAnalysisResult(results.find(r => r.status === 'MISMATCH') ||
        results.find(r => r.status === 'ERROR') || results.find(r => r.status !== 'VERIFIED') || results[0]);
      setImageAnalysisLoading(false);
    });
    return () => controller.abort();
  }, [category, photoText, form.images, retry]);

  const { gettingGPS, getGPS, pin, changeLocation } = useLocationDetection(setForm);

  const handleImages = async e => {
    const index = replaceIndex.current;
    replaceIndex.current = null;
    setReadingPhotos(true);
    try {
      const photos = await readPhotos(e.target, form.images.length - (index === null ? 0 : 1));
      if (photos.length) setForm(prev => ({
        ...prev, images: [...prev.images.filter((_, i) => i !== index), ...photos]
      }));
    } catch (err) { toast.error(err.message); }
    finally { setReadingPhotos(false); }
  };

  // ── Validation ───────────────────────────────────────────────────
  const validateStep = () => {
    if (step === 1) {
      if (!form.description.trim() && !form.audio_transcript.trim()) {
        toast.error(tr("Please describe the complaint or use voice input")); return false;
      }
      if ((form.description + form.audio_transcript).trim().length < 10) {
        toast.error(tr("Please provide more detail (at least 10 characters)")); return false;
      }
      if (nlpLoading) { toast(tr('Checking complaint...')); return false; }
      if (preview?.manual_selection && !form.manual_category) { toast.error(tr("Choose a category")); return false; }
      if (form.images.length && imageAnalysisResult?.status === 'ERROR') {
        toast.error(imageAnalysisResult.error);
        return false;
      }
      if (readingPhotos || imageAnalysisLoading || (form.images.length && !imageAnalysisResult && (nlpLoading || category))) {
        toast(tr("Analyzing image with AI... please wait a moment."), { icon: '⏳' });
        return false;
      }
      if (form.images.length > 0 && imageAnalysisResult && imageAnalysisResult.status === 'MISMATCH') {
        toast.error(tr("Uploaded image does not match your complaint. Please upload a related photo or remove it to proceed."));
        return false;
      }
    }
    if (step === 2) {
      if (gettingGPS) return false;
      if (!form.state_id) { toast.error(tr("Please use GPS or select your State")); return false; }
      if (!form.district_id) { toast.error(tr("Please select your District")); return false; }
    }
    return true;
  };

  // ── Submit ───────────────────────────────────────────────────────
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (isRecording && recognition) recognition.stop();
    setLoading(true);
    try {
      const res = await complaintsAPI.file({ ...form, manual_category: preview?.manual_selection ? form.manual_category : undefined });
      const { complaint, auto_detection } = res;
      // Clear draft on success
      localStorage.removeItem('complaint_draft_' + user.id);
      toast.success(
        `${tr("Complaint filed!")}\n${tr("Ticket")} ${complaint.ticket_number}\n${tr("Routed to")} ${tr(auto_detection?.department)}`,
        { duration: 5000 }
      );
      navigate(`/complaint/${complaint.id}`);
    } catch (err) {
      if (err.status === 422) setStep(1);
      toast.error(err.message || 'Failed to file complaint. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const priorityColor = { critical: '#B71C1C', high: '#E65100', medium: '#F57F17', low: '#33691E' };
  const deptColor = nlpResult?.departmentCode ? (DEPT_COLORS[nlpResult.departmentCode] || '#1A237E') : '#1A237E';

  return (
    <div style={{ maxWidth: 720, margin: '0 auto' }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">{tr("File a Complaint")}</h1>
          <p className="page-subtitle">{tr("Describe your issue — we'll automatically detect the right department")}</p>
        </div>
      </div>

      {/* Step indicator */}
      <div style={{
        background: 'var(--surface)', border: '1px solid var(--border)',
        borderRadius: 'var(--radius)', padding: '16px 24px', marginBottom: 20,
        display: 'flex', alignItems: 'center', gap: 0
      }}>
        {[{ n: 1, label: tr("Describe Issue") }, { n: 2, label: tr("Location") }, { n: 3, label: tr("Submit") }]
          .map((s, i, arr) => (
            <React.Fragment key={s.n}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div style={{
                  width: 30, height: 30, borderRadius: '50%', display: 'flex',
                  alignItems: 'center', justifyContent: 'center', fontWeight: 800, fontSize: '0.85rem',
                  background: step > s.n ? '#2E7D32' : step === s.n ? '#E65100' : '#E0E3EF',
                  color: step >= s.n ? 'white' : '#9EA3B8', transition: 'all 0.3s'
                }}>
                  {step > s.n ? '✓' : s.n}
                </div>
                <span style={{
                  fontSize: '0.85rem', fontWeight: 600,
                  color: step === s.n ? '#E65100' : step > s.n ? '#2E7D32' : '#9EA3B8'
                }}>{s.label}</span>
              </div>
              {i < arr.length - 1 && (
                <div style={{ flex: 1, height: 2, margin: '0 12px', background: step > s.n ? '#2E7D32' : '#E0E3EF', transition: 'background 0.3s' }} />
              )}
            </React.Fragment>
          ))}
      </div>

      <div className="card">

        {/* ══ STEP 1: Describe Issue ══════════════════════════════════ */}
        {step === 1 && (
          <div>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.1rem', fontWeight: 700, marginBottom: 4 }}>
              {tr("Step 1: Describe Your Issue")}
            </h2>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem', marginBottom: 20 }}>
              {tr("Type or speak your complaint in any language. Our system will automatically identify the department.")}
            </p>

            {/* Language selector */}
            <div className="form-group">
              <label className="form-label">{tr("Select Your Language")}</label>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {Object.entries(LANG_LABELS).map(([code, label]) => (
                  <button key={code} type="button"
                    onClick={() => setSelectedLang(code)}
                    style={{
                      padding: '6px 14px', borderRadius: 20, border: '2px solid',
                      borderColor: selectedLang === code ? 'var(--primary)' : 'var(--border)',
                      background: selectedLang === code ? 'var(--primary-light)' : 'white',
                      color: selectedLang === code ? 'var(--primary)' : 'var(--text-secondary)',
                      fontWeight: selectedLang === code ? 700 : 400,
                      fontSize: '0.82rem', cursor: 'pointer', transition: 'all 0.15s'
                    }}>
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">{tr("Voice Input (Speak your complaint)")}</label>
              {voiceSupported ? (
                <button
                  type="button"
                  onClick={toggleVoice}
                  style={{
                    width: '100%', padding: '16px', borderRadius: 'var(--radius)',
                    border: `3px solid ${isRecording ? '#C62828' : 'var(--border)'}`,
                    background: isRecording ? '#FFEBEE' : 'var(--surface-2)',
                    cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                    gap: 12, fontSize: '0.95rem', fontWeight: 600,
                    color: isRecording ? '#C62828' : 'var(--text-secondary)',
                    transition: 'all 0.2s',
                    animation: isRecording ? 'pulse 1.5s infinite' : 'none'
                  }}
                >
                  <div style={{ fontSize: '0.8rem', fontWeight: 700, padding: '4px 8px', borderRadius: 4, background: isRecording ? '#C62828' : 'var(--text-secondary)', color: 'white' }}>
                    {isRecording ? 'REC' : 'MIC'}
                  </div>
                  <div>
                    <div>{isRecording ? tr("Recording... Tap to stop") : `${tr("Speak in")} ${LANG_LABELS[selectedLang]}`}</div>
                    {isRecording && <div style={{ fontSize: '0.75rem', opacity: 0.7, fontWeight: 400 }}>{tr("Listening for your complaint...")}</div>}
                  </div>
                  {isRecording && (
                    <div style={{ display: 'flex', gap: 3, alignItems: 'center' }}>
                      {[1,2,3,4].map(i => (
                        <div key={i} style={{
                          width: 4, background: '#C62828', borderRadius: 2,
                          animation: `wave ${0.4 + i*0.1}s ease-in-out infinite alternate`,
                          height: `${8 + i * 4}px`
                        }} />
                      ))}
                    </div>
                  )}
                </button>
              ) : (
                <div style={{
                  padding: '14px 16px', borderRadius: 'var(--radius)',
                  background: 'var(--surface-2)', border: '1px solid var(--border)',
                  fontSize: '0.85rem', color: 'var(--text-muted)',
                  display: 'flex', alignItems: 'center', gap: 10
                }}>
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <line x1="1" y1="1" x2="23" y2="23"/>
                    <path d="M9 9v3a3 3 0 005.12 2.12M15 9.34V4a3 3 0 00-5.94-.6"/>
                    <path d="M17 16.95A7 7 0 015 12v-2m14 0v2a7 7 0 01-.11 1.23"/>
                    <line x1="12" y1="19" x2="12" y2="23"/>
                    <line x1="8" y1="23" x2="16" y2="23"/>
                  </svg>
                  {tr("Voice input is not supported in your browser. Please use Chrome or Edge, or type your complaint below.")}
                </div>
              )}
              <p className="form-hint">{tr("Works best in Chrome or Edge browser. Supports all Indian languages.")}</p>
            </div>

            {/* Title */}
            <div className="form-group">
              <div className="form-label-row">
                <label className="form-label">{tr("Complaint Title")} <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>{tr("(optional — auto-generated if blank)")}</span></label>
                <SpeakButton
                  text={buildFieldPrompt('complaintTitle', '', LANG_CODES[selectedLang] || 'en-IN')}
                  lang={LANG_CODES[selectedLang] || 'en-IN'}
                  size="sm"
                  translate={false}
                />
              </div>
              <input
                className="form-control"
                placeholder={tr("e.g., Road pothole near market, No water supply in colony...")}
                value={form.title}
                onChange={e => setForm(p => ({ ...p, title: e.target.value }))}
                maxLength={200}
              />
            </div>

            {/* Description */}
            <div className="form-group">
              <div className="form-label-row">
                <label className="form-label">
                  {tr("Describe the Problem")} <span className="required">*</span>
                </label>
                <SpeakButton
                  text={buildFieldPrompt('describeIssue', '', LANG_CODES[selectedLang] || 'en-IN')}
                  lang={LANG_CODES[selectedLang] || 'en-IN'}
                  size="sm"
                  translate={false}
                />
              </div>
              <textarea
                className="form-control"
                placeholder={tr("Type your complaint here") + " (" + LANG_LABELS[selectedLang] + ")"}
                value={form.description}
                onChange={e => setForm(p => ({ ...p, description: e.target.value }))}
                rows={6}
                style={{ resize: 'vertical' }}
              />
              <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4 }}>
                <span className="form-hint">{tr("More detail = faster resolution. Include location, duration, impact.")}</span>
                <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{form.description.length} {tr("chars")}</span>
              </div>
              {form.description.trim().length > 0 && (
                <div className="description-readout-row" style={{ marginTop: 8 }}>
                  <SpeakButton
                    {...buildDescriptionReadout(form.description, LANG_CODES[selectedLang] || 'en-IN')}
                    variant="pill"
                    label={tr("Hear description")}
                  />
                </div>
              )}
            </div>

            {/* Live NLP Preview Card */}
            {(nlpLoading || nlpResult) && (
              <div style={{
                borderRadius: 'var(--radius)', padding: 16, marginBottom: 16,
                border: `2px solid ${deptColor}30`,
                background: `${deptColor}08`
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                  <span style={{ fontWeight: 700, fontSize: '0.9rem', color: '#1A1A2E' }}>
                    {tr("AI Auto-Detection")}
                  </span>
                  {nlpLoading && <div className="loading-spinner" style={{ width: 14, height: 14, borderWidth: 2 }} />}
                </div>

                {nlpResult && !nlpLoading && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                    <div style={{ background: 'white', borderRadius: 8, padding: '10px 14px', border: '1px solid #E0E3EF' }}>
                      <div style={{ fontSize: '0.7rem', color: '#9EA3B8', marginBottom: 2, textTransform: 'uppercase', letterSpacing: 1 }}>{tr("Department Routed To")}</div>
                      <div style={{ fontWeight: 800, fontSize: '0.95rem', color: deptColor }}>
                        {tr(nlpResult.department)}
                      </div>
                      <div style={{ fontSize: '0.72rem', color: '#5C6080', marginTop: 4 }}>
                        {tr(nlpResult.routing_reason)}
                      </div>
                    </div>

                    <div style={{ background: 'white', borderRadius: 8, padding: '10px 14px', border: '1px solid #E0E3EF' }}>
                      <div style={{ fontSize: '0.7rem', color: '#9EA3B8', marginBottom: 2, textTransform: 'uppercase', letterSpacing: 1 }}>{tr("Priority & SLA")}</div>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                        <span style={{
                          background: priorityColor[nlpResult.priority] + '20',
                          color: priorityColor[nlpResult.priority],
                          borderRadius: 20, padding: '2px 10px', fontSize: '0.75rem', fontWeight: 700
                        }}>
                          {categoryLabel(nlpResult.priority)}
                        </span>
                        <span style={{ fontSize: '0.82rem', fontWeight: 700, color: '#1A1A2E' }}>
                          {nlpResult.slaHours}{tr("h to resolve")}
                        </span>
                      </div>
                      <div style={{ fontSize: '0.72rem', color: '#5C6080', marginTop: 4 }}>
                        {tr("SLA calculated based on issue type & urgency")}
                      </div>
                    </div>

                    <div style={{ background: 'white', borderRadius: 8, padding: '10px 14px', border: '1px solid #E0E3EF' }}>
                      <div style={{ fontSize: '0.7rem', color: '#9EA3B8', marginBottom: 2, textTransform: 'uppercase', letterSpacing: 1 }}>{tr("Category Detected")}</div>
                      <div style={{ fontWeight: 700, fontSize: '0.85rem' }}>
                        {categoryLabel(nlpResult.category)}
                      </div>
                      <div style={{ fontSize: '0.72rem', color: '#9EA3B8' }}>
                        {tr("Confidence:")} {Math.round((nlpResult.confidence || 0) * 100)}%
                      </div>
                    </div>

                    {nlpResult.keywords?.length > 0 && (
                      <div style={{ background: 'white', borderRadius: 8, padding: '10px 14px', border: '1px solid #E0E3EF' }}>
                        <div style={{ fontSize: '0.7rem', color: '#9EA3B8', marginBottom: 6, textTransform: 'uppercase', letterSpacing: 1 }}>{tr("Keywords")}</div>
                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                          {nlpResult.keywords.slice(0, 5).map(k => (
                            <span key={k} style={{ background: '#E8EAF6', color: '#3949AB', borderRadius: 10, padding: '2px 8px', fontSize: '0.7rem', fontWeight: 600 }}>
                              {k}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
                {nlpResult && !nlpLoading && (
                  <div className="description-readout-row" style={{ marginTop: 12 }}>
                    <SpeakButton
                      text={buildClassificationReadout(nlpResult, LANG_CODES[selectedLang] || 'en-IN')}
                      lang={LANG_CODES[selectedLang] || 'en-IN'}
                      variant="pill"
                      label={tr("Hear classification")}
                      translate={false}
                    />
                  </div>
                )}
              </div>
            )}

            {preview?.manual_selection && (
              <label className="form-group">
                {tr("Select a category for this complaint")}
                <select className="form-control" value={form.manual_category || ''}
                  onChange={e => setForm(prev => ({ ...prev, manual_category: e.target.value }))}>
                  <option value="">{tr("Choose a category")}</option>
                  {CATEGORIES.map(code => <option key={code} value={code}>{categoryLabel(code)}</option>)}
                </select>
              </label>
            )}

            {/* Photo upload */}
            <div className="form-group">
              <label className="form-label">{tr("Add Photos")} <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>{tr("(optional, max 5)")}</span></label>
              <div
                className="image-upload-area"
                onClick={() => { replaceIndex.current = null; fileInputRef.current?.click(); }}
                style={{ padding: 20 }}
              >
                <div style={{ fontSize: '1.2rem', marginBottom: 6, fontWeight: 700, color: 'var(--text-secondary)' }}>{tr("UPLOAD")}</div>
                <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', margin: 0 }}>
                  {tr("Click to upload photos of the issue")}
                </p>
                <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', margin: '4px 0 0' }}>
                  {tr("JPEG, PNG or WebP, up to 5 MB each")}
                </p>
              </div>
              <input ref={fileInputRef} type="file" style={{ display: 'none' }} accept="image/jpeg,image/png,image/webp" multiple onChange={handleImages} />
              {form.images.length > 0 && (
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
                  {form.images.map((img, i) => (
                    <div key={i} style={{ position: 'relative' }}>
                      <img src={img} alt="" style={{ width: 76, height: 76, objectFit: 'cover', borderRadius: 8, border: '2px solid var(--border)' }} />
                      <button type="button"
                        onClick={() => {
                          const updated = form.images.filter((_, j) => j !== i);
                          setForm(p => ({ ...p, images: updated }));
                        }}
                        style={{
                          position: 'absolute', top: -6, right: -6, width: 20, height: 20,
                          borderRadius: '50%', background: 'var(--danger)', color: 'white',
                          border: '2px solid white', cursor: 'pointer', fontSize: '0.6rem', fontWeight: 800
                        }}>✕</button>
                    </div>
                  ))}
                </div>
              )}

              {/* Auto-analyzing status */}
              {form.images.length > 0 && imageAnalysisLoading && (
                <div style={{
                  marginTop: 12, padding: 10, borderRadius: 8,
                  background: '#E3F2FD',
                  border: '1px solid #90CAF9',
                  display: 'flex', alignItems: 'center', gap: 8,
                  fontSize: '0.85rem', color: '#1976D2'
                }}>
                  <div className="loading-spinner" style={{ width: 14, height: 14, borderWidth: 2 }} />
                  <span>{tr("Analyzing photo with AI Vision...")}</span>
                </div>
              )}

              {imageAnalysisResult?.status === 'ERROR' && (
                <div role="alert">
                  {imageAnalysisResult.error}
                  <button type="button" className="btn btn-outline" onClick={() => setRetry(n => n + 1)}>{tr("Retry")}</button>
                </div>
              )}
              {/* Image Analysis Results - Mismatch Warning */}
              {imageAnalysisResult && imageAnalysisResult.status === 'MISMATCH' && (
                <div style={{
                  marginTop: 16, padding: 14, borderRadius: 8,
                  background: '#FFEBEE',
                  border: '2px solid #F44336'
                }}>
                  <div style={{ fontWeight: 700, marginBottom: 6, fontSize: '0.95rem', color: '#C62828', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span>❌</span> {tr("Image Does Not Match Your Issue (#")}{imageAnalysisResult.index + 1})
                  </div>
                  <div style={{ fontSize: '0.85rem', color: '#B71C1C', lineHeight: 1.5, marginBottom: 12 }}>
                    ⚠️ {tr(imageAnalysisResult.mismatch_details?.analysis_explanation) || tr("The uploaded image does not appear to match the reported issue. Please upload a photo of the actual issue to proceed.")}
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button type="button"
                      onClick={() => { replaceIndex.current = imageAnalysisResult.index; fileInputRef.current?.click(); }}
                      style={{
                        background: '#C62828', color: 'white', border: 'none',
                        borderRadius: 6, padding: '7px 14px', fontSize: '0.82rem',
                        fontWeight: 700, cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 6
                      }}>
                      {tr("🔄 Upload Related Photo")}
                    </button>
                    <button type="button"
                      onClick={() => {
                        setForm(p => ({ ...p, images: p.images.filter((_, i) => i !== imageAnalysisResult.index) }));
                        setImageAnalysisResult(null);
                        toast.success(tr("Mismatched photo removed"));
                      }}
                      style={{
                        background: 'white', color: '#C62828', border: '1px solid #C62828',
                        borderRadius: 6, padding: '7px 14px', fontSize: '0.82rem',
                        fontWeight: 700, cursor: 'pointer'
                      }}>
                      {tr("🗑️ Remove Photo & Proceed")}
                    </button>
                  </div>
                </div>
              )}

              {/* Verified status */}
              {imageAnalysisResult && imageAnalysisResult.status === 'VERIFIED' && (
                <div style={{
                  marginTop: 16, padding: 14, borderRadius: 8,
                  background: '#E8F5E9',
                  border: '2px solid #4CAF50'
                }}>
                  <div style={{ fontWeight: 700, marginBottom: 6, fontSize: '0.95rem', color: '#2E7D32', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span>✅</span> {tr("Image Verified")}
                  </div>
                  <div style={{ fontSize: '0.85rem', color: '#1B5E20', lineHeight: 1.5 }}>
                    {tr("Image matches your complaint description")}
                  </div>
                </div>
              )}

              {/* Attached / Pending status */}
              {imageAnalysisResult && (imageAnalysisResult.status === 'ATTACHED' || imageAnalysisResult.status === 'UNCERTAIN') && (
                <div style={{
                  marginTop: 16, padding: '10px 14px', borderRadius: 8,
                  background: 'var(--surface-2, #F8F9FA)',
                  border: '1px solid var(--border, #E0E0E0)',
                  display: 'flex', alignItems: 'center', gap: 10
                }}>
                  <span style={{ fontSize: '1.1rem' }}>📷</span>
                  <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary, #555)' }}>
                    <strong>{tr("Photo attached.")}</strong> {tr("Will be reviewed by the assigned officer.")}
                  </div>
                </div>
              )}
            </div>

            <button type="button" className="btn btn-primary w-full btn-lg" onClick={() => validateStep() && setStep(2)}>
              {tr("Next: Add Location")}
            </button>
          </div>
        )}

        {/* ══ STEP 2: Location ════════════════════════════════════════ */}
        {step === 2 && (
          <div>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.1rem', fontWeight: 700, marginBottom: 4 }}>
              {tr("Step 2: Where is the Problem?")}
            </h2>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem', marginBottom: 16 }}>
              {tr("Search your area, drag the pin on the map, or use GPS to pinpoint the exact location")}
            </p>

            {/* Interactive Map & Locality Search */}
            <InteractiveLocationPicker form={form} pin={pin} />

            {/* GPS Button */}
            <button type="button" className="btn w-full" onClick={getGPS} disabled={gettingGPS}
              style={{
                marginBottom: 16, padding: '12px', fontSize: '0.9rem',
                background: form.latitude ? '#E8F5E9' : 'var(--secondary)',
                color: form.latitude ? '#2E7D32' : 'white',
                border: form.latitude ? '2px solid #A5D6A7' : 'none',
                borderRadius: 'var(--radius)', fontWeight: 700, cursor: 'pointer',
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10
              }}>
              {gettingGPS
                ? <><div className="loading-spinner" style={{ width: 18, height: 18, borderWidth: 2, borderTopColor: 'white' }} /> {tr("Getting your location...")}</>
                : form.latitude
                  ? `📍 ${tr("GPS coordinates")} ${parseFloat(form.latitude).toFixed(4)}, ${parseFloat(form.longitude).toFixed(4)}`
                  : tr("🎯 Use My Current GPS Device Location")
              }
            </button>

            {form.latitude && (
              <div style={{ background: '#E8F5E9', border: '1px solid #A5D6A7', borderRadius: 'var(--radius)', padding: '10px 14px', marginBottom: 16, fontSize: '0.85rem', color: '#2E7D32', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <strong>{tr("Location pinned.")}</strong> {form.address && <span>{form.address}</span>}
                </div>
                <button type="button" onClick={() => changeLocation({ latitude: '', longitude: '' })}
                  style={{ background: 'none', border: 'none', color: '#C62828', cursor: 'pointer', fontSize: '0.8rem', padding: '2px 6px', fontWeight: 600 }}>
                  {tr("✕ Reset Pin")}
                </button>
              </div>
            )}

            <div style={{ textAlign: 'center', margin: '8px 0 16px', color: 'var(--text-muted)', fontSize: '0.85rem' }}>
              {tr("— Verify or adjust administrative zone dropdowns below —")}
            </div>

            {/* Location hierarchy */}
            <LocationSelector value={form} onChange={changeLocation} required />

            <div className="form-group">
              <label className="form-label">{tr("Full Address")}</label>
              <textarea className="form-control" rows={2}
                placeholder={tr("House No, Street Name, Area, Colony...")}
                value={form.address} onChange={e => changeLocation({ address: e.target.value })} />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div className="form-group">
                <label className="form-label">{tr("Nearby Landmark")}</label>
                <input className="form-control" placeholder={tr("Near school, temple, market...")}
                  value={form.landmark} onChange={e => changeLocation({ landmark: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label">{tr("Pincode")}</label>
                <input className="form-control" placeholder={tr("6-digit pincode")} maxLength="6"
                  value={form.pincode} onChange={e => changeLocation({ pincode: e.target.value })} />
              </div>
            </div>

            <div style={{ display: 'flex', gap: 10 }}>
              <button type="button" className="btn btn-ghost w-full" onClick={() => setStep(1)}>{tr("Back")}</button>
              <button type="button" className="btn btn-primary w-full btn-lg" onClick={() => validateStep() && setStep(3)}>
                {tr("Next: Review & Submit")}
              </button>
            </div>
          </div>
        )}

        {/* ══ STEP 3: Review & Submit ══════════════════════════════════ */}
        {step === 3 && (
          <form onSubmit={handleSubmit}>
            <h2 style={{ fontFamily: 'var(--font-heading)', fontSize: '1.1rem', fontWeight: 700, marginBottom: 20 }}>
              {tr("Step 3: Review & Submit")}
            </h2>

            {/* Summary */}
            <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 'var(--radius)', padding: 16, marginBottom: 20 }}>
              <h3 style={{ fontWeight: 700, fontSize: '0.9rem', marginBottom: 12, color: 'var(--text-secondary)' }}>{tr("Complaint Summary")}</h3>
              <div style={{ display: 'grid', gap: 8, fontSize: '0.875rem' }}>
                {form.title && <div><strong>{tr("Title:")}</strong> {form.title}</div>}
                <div><strong>{tr("Description:")}</strong> {(form.description || form.audio_transcript || '').substring(0, 120)}...</div>
                {form.address && <div><strong>{tr("Address:")}</strong> {form.address}</div>}
                {nlpResult && (
                  <>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 4 }}>
                      <span style={{ background: deptColor + '15', color: deptColor, borderRadius: 6, padding: '3px 10px', fontSize: '0.78rem', fontWeight: 700 }}>
                        {tr(nlpResult.department)}
                      </span>
                      <span style={{ background: priorityColor[nlpResult.priority] + '15', color: priorityColor[nlpResult.priority], borderRadius: 6, padding: '3px 10px', fontSize: '0.78rem', fontWeight: 700 }}>
                        {categoryLabel(nlpResult.priority)} {tr("PRIORITY")}
                      </span>
                      <span style={{ background: '#E8EAF6', color: '#3949AB', borderRadius: 6, padding: '3px 10px', fontSize: '0.78rem', fontWeight: 700 }}>
                        {tr("SLA:")} {nlpResult.slaHours}h
                      </span>
                    </div>
                  </>
                )}
                {form.images.length > 0 && <div>{form.images.length} {tr("photo(s) attached")}</div>}
              </div>
            </div>

            {/* Visibility options */}
            <div style={{ marginBottom: 16 }}>
              <label style={{ display: 'block', fontWeight: 600, fontSize: '0.875rem', marginBottom: 10 }}>
                {tr("Identity Preference")}
              </label>
              <div style={{
                display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                padding: '14px 16px', border: '2px solid var(--border)',
                borderRadius: 'var(--radius-sm)', background: 'var(--surface-2)'
              }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>
                    {form.is_anonymous ? tr("Filing Anonymously") : tr("Filing as Yourself")}
                  </div>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 2 }}>
                    {form.is_anonymous
                      ? tr("Your name will show as \"Anonymous\" on the public feed")
                      : tr("Your name will be visible on the public feed")}
                  </div>
                </div>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', userSelect: 'none' }}>
                  <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{tr("Anonymous")}</span>
                  <div
                    onClick={() => setForm(p => ({ ...p, is_anonymous: !p.is_anonymous }))}
                    style={{
                      width: 44, height: 24, borderRadius: 12, cursor: 'pointer', transition: 'background 0.2s',
                      background: form.is_anonymous ? 'var(--primary)' : '#CBD5E0',
                      position: 'relative', flexShrink: 0
                    }}>
                    <div style={{
                      position: 'absolute', top: 3, left: form.is_anonymous ? 23 : 3,
                      width: 18, height: 18, borderRadius: '50%', background: 'white',
                      transition: 'left 0.2s', boxShadow: '0 1px 3px rgba(0,0,0,0.2)'
                    }} />
                  </div>
                </label>
              </div>
              <div style={{ marginTop: 10 }}>
                <label style={{
                  display: 'flex', alignItems: 'flex-start', gap: 12, cursor: 'pointer',
                  padding: '12px 14px', border: `2px solid ${form.is_public ? 'var(--primary)' : 'var(--border)'}`,
                  borderRadius: 'var(--radius-sm)', background: form.is_public ? 'var(--primary-light)' : 'white',
                  transition: 'all 0.15s'
                }}>
                  <input type="checkbox" checked={form.is_public}
                    onChange={e => setForm(p => ({ ...p, is_public: e.target.checked }))}
                    style={{ width: 18, height: 18, marginTop: 2, accentColor: 'var(--primary)' }} />
                  <div>
                    <div style={{ fontWeight: 600 }}>{tr("Show on public feed")}</div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 2 }}>
                      {tr("Other citizens can see, upvote and support your complaint — helps escalate faster")}
                    </div>
                  </div>
                </label>
              </div>
            </div>

            <div style={{ background: '#E3F2FD', border: '1px solid #90CAF9', borderRadius: 8, padding: '10px 14px', marginBottom: 16, fontSize: '0.82rem', color: '#0277BD' }}>
              {tr("Note: By submitting you confirm this information is accurate. Filing false complaints may result in account suspension.")}
            </div>

            <div style={{ display: 'flex', gap: 10 }}>
              <button type="button" className="btn btn-ghost w-full" onClick={() => setStep(2)}>{tr("Back")}</button>
              <button type="submit" className="btn btn-primary w-full btn-lg" disabled={loading}>
                {loading
                  ? <><div className="loading-spinner" style={{ width: 18, height: 18, borderWidth: 2 }} /> {tr("Submitting...")}</>
                  : tr("Submit Complaint")
                }
              </button>
            </div>
          </form>
        )}
      </div>

      <style>{`
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.7; } }
        @keyframes wave {
          0% { transform: scaleY(0.5); }
          100% { transform: scaleY(1.2); }
        }
      `}</style>
    </div>
  );
}
