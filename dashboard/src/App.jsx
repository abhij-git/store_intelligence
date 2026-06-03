import React, { useState, useEffect, useRef } from 'react';
import { 
  Users, ShoppingBag, Timer, ShieldAlert, Activity, RefreshCw, 
  Map, TrendingUp, CheckCircle2, AlertTriangle, Upload, Film, Play, Terminal
} from 'lucide-react';

const API_BASE_URL = 'http://localhost:8000';

function App() {
  const [storeId, setStoreId] = useState('ST1076'); // Default to Store 1 (sample events use ST1076)
  const [metrics, setMetrics] = useState(null);
  const [funnel, setFunnel] = useState(null);
  const [heatmap, setHeatmap] = useState([]);
  const [anomalies, setAnomalies] = useState([]);
  const [health, setHealth] = useState(null);
  const [events, setEvents] = useState([]);
  const [pipelineStatus, setPipelineStatus] = useState(null);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadMessage, setUploadMessage] = useState('');
  const [lastRefreshed, setLastRefreshed] = useState(null);
  const fileInputRef = useRef(null);

  const fetchStoreData = async () => {
    setLoading(true);
    try {
      // 1. Fetch Metrics
      const mRes = await fetch(`${API_BASE_URL}/stores/${storeId}/metrics`);
      if (mRes.ok) {
        const mData = await mRes.json();
        setMetrics(mData);
      }

      // 2. Fetch Funnel
      const fRes = await fetch(`${API_BASE_URL}/stores/${storeId}/funnel`);
      if (fRes.ok) {
        const fData = await fRes.json();
        setFunnel(fData);
      }

      // 3. Fetch Heatmap
      const hMapRes = await fetch(`${API_BASE_URL}/stores/${storeId}/heatmap`);
      if (hMapRes.ok) {
        const hMapData = await hMapRes.json();
        setHeatmap(hMapData.heatmap || []);
      }

      // 4. Fetch Anomalies
      const aRes = await fetch(`${API_BASE_URL}/stores/${storeId}/anomalies`);
      if (aRes.ok) {
        const aData = await aRes.json();
        setAnomalies(aData);
      }

      // 5. Fetch Health Check
      const hRes = await fetch(`${API_BASE_URL}/health`);
      if (hRes.ok) {
        const hData = await hRes.json();
        setHealth(hData);
      }

      // 6. Fetch Recent Events (New Live Feed)
      const eRes = await fetch(`${API_BASE_URL}/stores/${storeId}/events?limit=25`);
      if (eRes.ok) {
        const eData = await eRes.json();
        setEvents(eData);
      }

      // 7. Fetch Pipeline Status (New Processing Status)
      const pRes = await fetch(`${API_BASE_URL}/stores/${storeId}/pipeline-status`);
      if (pRes.ok) {
        const pData = await pRes.json();
        setPipelineStatus(pData);
      }

      setLastRefreshed(new Date().toLocaleTimeString());
    } catch (error) {
      console.error('Error fetching dashboard telemetry:', error);
    } finally {
      setLoading(false);
    }
  };

  // Poll for live updates every 3 seconds to show real-time stream processing
  useEffect(() => {
    fetchStoreData();
    const interval = setInterval(fetchStoreData, 3000);
    return () => clearInterval(interval);
  }, [storeId]);

  // Video Upload Handler (New feature)
  const handleVideoUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    setUploading(true);
    setUploadMessage('Uploading CCTV footage stream...');
    
    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await fetch(`${API_BASE_URL}/stores/${storeId}/upload-video`, {
        method: 'POST',
        body: formData,
      });

      if (response.ok) {
        const resData = await response.json();
        setUploadMessage('Upload Complete! Triggering detection pipeline...');
        setTimeout(() => {
          setUploadMessage('');
          fetchStoreData();
        }, 3000);
      } else {
        setUploadMessage('Failed to upload video. Please try again.');
      }
    } catch (error) {
      console.error('Error uploading video:', error);
      setUploadMessage('Connection error during upload.');
    } finally {
      setUploading(false);
    }
  };

  // Helper to determine anomaly severity color
  const getSeverityStyle = (severity) => {
    switch (severity.toUpperCase()) {
      case 'CRITICAL':
        return { border: '1px solid rgba(239, 68, 68, 0.3)', background: 'rgba(239, 68, 68, 0.05)', color: '#ef4444' };
      case 'WARN':
        return { border: '1px solid rgba(245, 158, 11, 0.3)', background: 'rgba(245, 158, 11, 0.05)', color: '#f59e0b' };
      default:
        return { border: '1px solid rgba(6, 182, 212, 0.3)', background: 'rgba(6, 182, 212, 0.05)', color: '#06b6d4' };
    }
  };

  // Helper to assign heatmap color intensities
  const getHeatmapColor = (score) => {
    if (score >= 80) return 'rgba(236, 72, 153, 0.25)'; // Hot pink glow (highly popular)
    if (score >= 50) return 'rgba(168, 85, 247, 0.20)'; // Purple glow
    if (score >= 20) return 'rgba(6, 182, 212, 0.15)';  // Cyan glow (medium traffic)
    return 'rgba(255, 255, 255, 0.02)';                // Subtle dark gray
  };

  const getHeatmapBorder = (score) => {
    if (score >= 80) return 'rgba(236, 72, 153, 0.4)';
    if (score >= 50) return 'rgba(168, 85, 247, 0.3)';
    if (score >= 20) return 'rgba(6, 182, 212, 0.2)';
    return 'rgba(255, 255, 255, 0.05)';
  };

  // Helper to format event feeds elegantly
  const formatEventFeedLine = (event) => {
    const timeStr = event.timestamp.substring(11, 19);
    let detail = '';
    
    if (event.event_type === 'ZONE_ENTER') {
      detail = `-> Entered zone: ${event.metadata?.zone_name || event.zone_id}`;
    } else if (event.event_type === 'ZONE_DWELL') {
      detail = `-> Dwelling in: ${event.metadata?.zone_name || event.zone_id} (${Math.round(event.metadata?.dwell_ms/1000 || 0)}s)`;
    } else if (event.event_type === 'BILLING_QUEUE_JOIN') {
      detail = `-> Joined billing queue (Position: ${event.metadata?.queue_position_at_join || 1})`;
    } else if (event.event_type === 'ENTRY') {
      detail = `-> Entered Store`;
    } else if (event.event_type === 'EXIT') {
      detail = `-> Exited Store`;
    } else {
      detail = `-> Triggered ${event.event_type}`;
    }

    return (
      <div style={{ display: 'flex', gap: '8px', padding: '4px 0', borderBottom: '1px solid rgba(255,255,255,0.02)' }}>
        <span style={{ color: '#06b6d4', fontWeight: 600 }}>{timeStr}</span>
        <span style={{ color: '#a855f7', fontWeight: 700 }}>[{event.event_type}]</span>
        <span style={{ color: '#ec4899' }}>{event.visitor_id}</span>
        <span style={{ color: '#e5e7eb' }}>{detail}</span>
      </div>
    );
  };

  return (
    <div style={{ maxWidth: '1600px', margin: '0 auto', padding: '24px' }}>
      
      {/* Header Panel */}
      <header style={{ 
        display: 'flex', 
        justifyContent: 'space-between', 
        alignItems: 'center', 
        marginBottom: '32px',
        paddingBottom: '20px',
        borderBottom: '1px solid rgba(255, 255, 255, 0.05)'
      }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <span style={{ fontSize: '28px' }}>🔮</span>
            <h1 style={{ 
              fontSize: '28px', 
              fontWeight: 800, 
              letterSpacing: '-0.5px',
              background: 'linear-gradient(90deg, #fff 0%, #a855f7 50%, #06b6d4 100%)',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent'
            }}>
              APEX STORE INTELLIGENCE
            </h1>
            <span style={{ 
              fontSize: '11px', 
              fontWeight: 700, 
              background: 'rgba(6, 182, 212, 0.12)', 
              color: '#06b6d4', 
              padding: '3px 8px', 
              borderRadius: '40px',
              border: '1px solid rgba(6, 182, 212, 0.2)'
            }}>
              LIVE FEED SYNCED
            </span>
          </div>
          <p style={{ color: '#9ca3af', fontSize: '14px', marginTop: '4px' }}>
            Real-time conversion funnels, spatiotemporal track maps, and operational logs.
          </p>
        </div>

        {/* Store Selection Controls */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button 
            className={`selector-btn ${storeId === 'ST1076' ? 'active' : ''}`}
            onClick={() => setStoreId('ST1076')}
          >
            Store 1 (ST1076)
          </button>
          <button 
            className={`selector-btn ${storeId === 'ST2002' ? 'active' : ''}`}
            onClick={() => setStoreId('ST2002')}
          >
            Store 2 (ST2002)
          </button>
          
          <div style={{ 
            height: '24px', 
            width: '1px', 
            background: 'rgba(255,255,255,0.1)', 
            margin: '0 8px' 
          }} />

          {/* Refresh indicators */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#9ca3af', fontSize: '13px' }}>
            {loading ? (
              <RefreshCw size={16} className="spin" style={{ animation: 'spin 1s linear infinite', color: '#06b6d4' }} />
            ) : (
              <RefreshCw size={16} style={{ cursor: 'pointer', color: '#a855f7' }} onClick={fetchStoreData} />
            )}
            <span>Refreshed: {lastRefreshed || 'Pending...'}</span>
          </div>
        </div>
      </header>

      {/* Metrics Row */}
      <section className="dashboard-grid">
        {/* Metric Card 1: Unique Visitors */}
        <div className="glass-card cyan" style={{ padding: '24px', display: 'flex', alignItems: 'center', gap: '20px' }}>
          <div style={{ 
            background: 'rgba(6, 182, 212, 0.1)', 
            padding: '16px', 
            borderRadius: '12px', 
            color: '#06b6d4',
            border: '1px solid rgba(6, 182, 212, 0.15)'
          }}>
            <Users size={28} />
          </div>
          <div>
            <p style={{ color: '#9ca3af', fontSize: '13px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
              Unique Visitors
            </p>
            <h2 style={{ fontSize: '32px', fontWeight: 800, marginTop: '2px', color: '#fff' }}>
              {metrics ? metrics.unique_visitors : '0'}
            </h2>
            <span style={{ fontSize: '11px', color: '#10b981', display: 'flex', alignItems: 'center', gap: '2px', marginTop: '2px' }}>
              <span className="pulse-green-indicator" /> Live Session Count
            </span>
          </div>
        </div>

        {/* Metric Card 2: Conversion Rate */}
        <div className="glass-card" style={{ padding: '24px', display: 'flex', alignItems: 'center', gap: '20px' }}>
          <div style={{ 
            background: 'rgba(168, 85, 247, 0.1)', 
            padding: '16px', 
            borderRadius: '12px', 
            color: '#a855f7',
            border: '1px solid rgba(168, 85, 247, 0.15)'
          }}>
            <ShoppingBag size={28} />
          </div>
          <div>
            <p style={{ color: '#9ca3af', fontSize: '13px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
              Store Conversion Rate
            </p>
            <h2 style={{ fontSize: '32px', fontWeight: 800, marginTop: '2px', color: '#fff' }}>
              {metrics ? `${(metrics.conversion_rate * 100).toFixed(2)}%` : '0.00%'}
            </h2>
            <p style={{ fontSize: '11px', color: '#a855f7', marginTop: '2px' }}>
              North Star conversion metric
            </p>
          </div>
        </div>

        {/* Metric Card 3: Active Queue Depth */}
        <div className="glass-card" style={{ padding: '24px', display: 'flex', alignItems: 'center', gap: '20px' }}>
          <div style={{ 
            background: metrics?.queue_depth >= 5 ? 'rgba(239, 68, 68, 0.1)' : 'rgba(16, 185, 129, 0.1)', 
            padding: '16px', 
            borderRadius: '12px', 
            color: metrics?.queue_depth >= 5 ? '#ef4444' : '#10b981',
            border: metrics?.queue_depth >= 5 ? '1px solid rgba(239, 68, 68, 0.15)' : '1px solid rgba(16, 185, 129, 0.15)'
          }}>
            <Activity size={28} />
          </div>
          <div>
            <p style={{ color: '#9ca3af', fontSize: '13px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
              Billing Queue Depth
            </p>
            <h2 style={{ fontSize: '32px', fontWeight: 800, marginTop: '2px', color: '#fff' }}>
              {metrics ? metrics.queue_depth : '0'}
            </h2>
            <span style={{ fontSize: '11px', display: 'flex', alignItems: 'center', gap: '4px', color: metrics?.queue_depth >= 5 ? '#ef4444' : '#9ca3af' }}>
              {metrics?.queue_depth >= 5 ? (
                <>⚠️ Active Spike - Open Register</>
              ) : (
                <>🟢 Counter flow optimal</>
              )}
            </span>
          </div>
        </div>

        {/* Metric Card 4: Abandonment Rate */}
        <div className="glass-card" style={{ padding: '24px', display: 'flex', alignItems: 'center', gap: '20px' }}>
          <div style={{ 
            background: 'rgba(236, 72, 153, 0.1)', 
            padding: '16px', 
            borderRadius: '12px', 
            color: '#ec4899',
            border: '1px solid rgba(236, 72, 153, 0.15)'
          }}>
            <Timer size={28} />
          </div>
          <div>
            <p style={{ color: '#9ca3af', fontSize: '13px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
              Queue Abandonment Rate
            </p>
            <h2 style={{ fontSize: '32px', fontWeight: 800, marginTop: '2px', color: '#fff' }}>
              {metrics ? `${(metrics.abandonment_rate * 100).toFixed(1)}%` : '0.0%'}
            </h2>
            <p style={{ fontSize: '11px', color: '#ec4899', marginTop: '2px' }}>
              Left queue without purchasing
            </p>
          </div>
        </div>
      </section>

      {/* Main Dashboard Section */}
      <div className="main-content-grid">
        
        {/* Left Column: Funnel and Heatmap */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
          
          {/* Funnel Component */}
          <div className="glass-card" style={{ padding: '24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '20px' }}>
              <TrendingUp size={22} style={{ color: '#a855f7' }} />
              <h3 style={{ fontSize: '18px', fontWeight: 700 }}>Conversion Funnel Analysis</h3>
            </div>
            
            <div className="funnel-container">
              {funnel && funnel.stages ? funnel.stages.map((stage, idx) => (
                <div key={idx} className="funnel-stage">
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', color: '#9ca3af' }}>
                    <span style={{ fontWeight: 600, color: '#fff' }}>{stage.stage}</span>
                    <span>
                      {stage.count} visitors 
                      {idx > 0 && <span style={{ color: '#ec4899', marginLeft: '6px' }}>
                        (-{(stage.drop_off_rate_from_previous * 100).toFixed(0)}% Drop-off)
                      </span>}
                    </span>
                  </div>
                  <div className="funnel-bar-wrapper">
                    <div 
                      className="funnel-bar" 
                      style={{ width: `${(stage.percentage_of_total * 100).toFixed(0)}%` }} 
                    />
                    <span className="funnel-bar-text">
                      {(stage.percentage_of_total * 100).toFixed(0)}% Conversion
                    </span>
                  </div>
                </div>
              )) : (
                <p style={{ color: '#9ca3af', textAlign: 'center', padding: '20px' }}>No funnel telemetry received.</p>
              )}
            </div>
          </div>

          {/* Heatmap Grid Component */}
          <div className="glass-card" style={{ padding: '24px' }}>
            <div style={{ 
              display: 'flex', 
              justifyContent: 'space-between', 
              alignItems: 'center', 
              marginBottom: '20px' 
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <Map size={22} style={{ color: '#06b6d4' }} />
                <h3 style={{ fontSize: '18px', fontWeight: 700 }}>Product Zone Heatmap Grid</h3>
              </div>
              {metrics && (
                <span style={{ 
                  fontSize: '11px', 
                  color: heatmap.length > 0 ? '#10b981' : '#f59e0b', 
                  background: 'rgba(255,255,255,0.03)', 
                  padding: '4px 10px', 
                  borderRadius: '6px',
                  border: '1px solid rgba(255,255,255,0.05)'
                }}>
                  Confidence: {heatmap.length > 0 ? 'High (Data calibrated)' : 'Low (Fewer than 20 sessions)'}
                </span>
              )}
            </div>

            <div className="heatmap-grid">
              {heatmap.length > 0 ? heatmap.map((zone, index) => (
                <div 
                  key={index} 
                  className="heatmap-cell"
                  style={{ 
                    background: getHeatmapColor(zone.density_score),
                    borderColor: getHeatmapBorder(zone.density_score),
                    boxShadow: zone.density_score >= 50 ? `0 0 15px ${getHeatmapColor(zone.density_score)}` : 'none'
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div>
                      <h4 style={{ fontSize: '14px', fontWeight: 700, color: '#fff' }}>{zone.zone_name}</h4>
                      <span style={{ 
                        fontSize: '10px', 
                        background: 'rgba(255,255,255,0.05)', 
                        padding: '2px 6px', 
                        borderRadius: '4px',
                        color: '#9ca3af',
                        marginTop: '4px',
                        display: 'inline-block'
                      }}>
                        ID: {zone.zone_id.replace('PURPLLE_MUM_1076_', '')}
                      </span>
                    </div>
                    <span style={{ 
                      fontSize: '16px', 
                      fontWeight: 800, 
                      color: zone.density_score >= 80 ? '#ec4899' : '#06b6d4'
                    }}>
                      {zone.density_score.toFixed(0)}
                    </span>
                  </div>
                  
                  <div style={{ marginTop: '20px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', color: '#9ca3af', marginBottom: '4px' }}>
                      <span>Visits (Frequency):</span>
                      <span style={{ color: '#fff', fontWeight: 600 }}>{zone.visit_frequency}</span>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', color: '#9ca3af' }}>
                      <span>Avg Dwell time:</span>
                      <span style={{ color: '#fff', fontWeight: 600 }}>{zone.avg_dwell_seconds}s</span>
                    </div>
                    <div style={{ 
                      height: '4px', 
                      background: 'rgba(255,255,255,0.05)', 
                      borderRadius: '2px', 
                      marginTop: '10px',
                      overflow: 'hidden'
                    }}>
                      <div 
                        style={{ 
                          height: '100%', 
                          background: 'var(--color-cyan)', 
                          width: `${zone.density_score}%` 
                        }} 
                      />
                    </div>
                  </div>
                </div>
              )) : (
                <p style={{ color: '#9ca3af', textAlign: 'center', gridColumn: '1/-1', padding: '30px' }}>
                  No zone heatmap data received. Process clips to populate zones.
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Right Column: Pipeline Monitor, Event Feed, Anomalies */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
          
          {/* New Camera / Pipeline Status Section */}
          <div className="glass-card" style={{ padding: '24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
              <Film size={22} style={{ color: '#a855f7' }} />
              <h3 style={{ fontSize: '18px', fontWeight: 700 }}>Telemetry Pipeline Monitor</h3>
            </div>

            {pipelineStatus ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span>State:</span>
                  <span style={{ 
                    fontWeight: 700, 
                    color: pipelineStatus.status === 'PROCESSING' ? '#06b6d4' : '#9ca3af',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px'
                  }}>
                    <span className={pipelineStatus.status === 'PROCESSING' ? 'pulse-green-indicator' : 'pulse-red-indicator'} />
                    {pipelineStatus.status}
                  </span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Video Processing:</span>
                  <span style={{ color: '#fff', fontWeight: 600 }}>{pipelineStatus.active_file}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Frames Analysed:</span>
                  <span style={{ color: '#fff', fontWeight: 600 }}>{pipelineStatus.frames_processed.toLocaleString()}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Objects Detected:</span>
                  <span style={{ color: '#fff', fontWeight: 600 }}>{pipelineStatus.people_detected} people</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Metadata Ingested:</span>
                  <span style={{ color: '#06b6d4', fontWeight: 600 }}>{pipelineStatus.events_generated} events</span>
                </div>

                {/* Upload File button (Feature 4: Video Upload) */}
                <div style={{ borderTop: '1px solid rgba(255,255,255,0.05)', paddingTop: '14px', marginTop: '4px' }}>
                  <p style={{ fontSize: '12px', color: '#9ca3af', marginBottom: '8px' }}>
                    Upload store CCTV clip to execute the YOLOv8 pipeline:
                  </p>
                  <input 
                    type="file" 
                    accept="video/*" 
                    ref={fileInputRef}
                    onChange={handleVideoUpload}
                    style={{ display: 'none' }}
                  />
                  <button 
                    style={{ 
                      width: '100%', 
                      background: 'rgba(6, 182, 212, 0.1)', 
                      border: '1px dashed var(--color-cyan)',
                      color: 'var(--color-cyan)',
                      padding: '10px',
                      borderRadius: '8px',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: '8px',
                      fontWeight: 600,
                      transition: 'all 0.2s ease'
                    }}
                    onMouseOver={(e) => e.currentTarget.style.background = 'rgba(6, 182, 212, 0.15)'}
                    onMouseOut={(e) => e.currentTarget.style.background = 'rgba(6, 182, 212, 0.1)'}
                    onClick={() => fileInputRef.current.click()}
                    disabled={uploading}
                  >
                    <Upload size={16} />
                    {uploading ? 'Processing Stream...' : 'Upload CCTV Video'}
                  </button>
                  {uploadMessage && (
                    <p style={{ fontSize: '12px', color: '#f59e0b', marginTop: '6px', textAlign: 'center' }}>
                      {uploadMessage}
                    </p>
                  )}
                </div>
              </div>
            ) : (
              <p style={{ color: '#9ca3af', fontSize: '13px' }}>Connecting to pipeline status check...</p>
            )}
          </div>

          {/* New Live Event Feed Panel */}
          <div className="glass-card" style={{ padding: '24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
              <Terminal size={22} style={{ color: '#06b6d4' }} />
              <h3 style={{ fontSize: '18px', fontWeight: 700 }}>Live Telemetry Log</h3>
            </div>
            
            <div style={{ 
              background: '#04060b',
              border: '1px solid rgba(255,255,255,0.05)',
              borderRadius: '8px',
              height: '180px',
              overflowY: 'auto',
              padding: '12px',
              fontFamily: 'monospace',
              fontSize: '11px',
              display: 'flex',
              flexDirection: 'column-reverse', // New events float from bottom to top
            }}>
              {events.length > 0 ? (
                events.map((event, index) => (
                  <div key={index}>{formatEventFeedLine(event)}</div>
                ))
              ) : (
                <div style={{ color: '#6b7280', textAlign: 'center', marginTop: '60px' }}>
                  $ tail -f store_events.log<br/>
                  Listening for camera feeds...
                </div>
              )}
            </div>
          </div>

          {/* Active Anomalies Card */}
          <div className="glass-card" style={{ padding: '24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '20px' }}>
              <ShieldAlert size={22} style={{ color: '#ef4444' }} />
              <h3 style={{ fontSize: '18px', fontWeight: 700 }}>Operational Alerts</h3>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              {anomalies.length > 0 ? anomalies.map((anomaly, index) => (
                <div 
                  key={index} 
                  style={{ 
                    padding: '16px', 
                    borderRadius: '12px',
                    ...getSeverityStyle(anomaly.severity)
                  }}
                >
                  <div style={{ display: 'flex', justifycontent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                    <span style={{ fontWeight: 800, fontSize: '12px', letterSpacing: '0.5px' }}>
                      {anomaly.type}
                    </span>
                    <span style={{ 
                      fontSize: '10px', 
                      background: anomaly.severity === 'CRITICAL' ? 'rgba(239, 68, 68, 0.15)' : 'rgba(245, 158, 11, 0.15)',
                      padding: '2px 8px', 
                      borderRadius: '4px',
                      fontWeight: 700
                    }}>
                      {anomaly.severity}
                    </span>
                  </div>
                  <p style={{ fontSize: '13px', lineheight: 1.4, color: '#fff', marginBottom: '8px' }}>
                    {anomaly.message}
                  </p>
                  <div style={{ borderTop: '1px solid rgba(255,255,255,0.05)', paddingTop: '8px', fontSize: '12px' }}>
                    <span style={{ fontWeight: 600 }}>Action:</span> {anomaly.suggested_action}
                  </div>
                </div>
              )) : (
                <div style={{ 
                  textAlign: 'center', 
                  padding: '24px', 
                  background: 'rgba(255,255,255,0.01)',
                  borderRadius: '12px',
                  border: '1px dashed rgba(255,255,255,0.05)',
                  color: '#9ca3af'
                }}>
                  <CheckCircle2 size={36} style={{ color: '#10b981', marginBottom: '8px' }} />
                  <p style={{ fontSize: '13px' }}>All systems stable. No anomalies detected.</p>
                </div>
              )}
            </div>
          </div>

          {/* System Health Check Status */}
          <div className="glass-card" style={{ padding: '24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '20px' }}>
              <Activity size={22} style={{ color: '#10b981' }} />
              <h3 style={{ fontSize: '18px', fontWeight: 700 }}>Telemetry Status</h3>
            </div>

            {health ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                
                {/* Health Overall */}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '14px' }}>
                  <span>API Service Status:</span>
                  <span style={{ 
                    fontWeight: 700, 
                    color: health.status === 'OK' ? '#10b981' : '#f59e0b',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px'
                  }}>
                    <span className={health.status === 'OK' ? 'pulse-green-indicator' : 'pulse-red-indicator'} />
                    {health.status === 'OK' ? 'ONLINE (HEALTHY)' : 'DEGRADED'}
                  </span>
                </div>

                {/* DB status */}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '14px' }}>
                  <span>SQLite Engine:</span>
                  <span style={{ color: '#10b981', fontWeight: 600 }}>CONNECTED</span>
                </div>

                {/* Stale warnings check */}
                {health.warnings && health.warnings.length > 0 ? (
                  health.warnings.map((warning, index) => (
                    <div 
                      key={index} 
                      style={{ 
                        background: 'rgba(245,158,11,0.08)',
                        border: '1px solid rgba(245,158,11,0.2)',
                        padding: '12px',
                        borderRadius: '8px',
                        fontSize: '12px',
                        color: '#f59e0b',
                        display: 'flex',
                        gap: '8px'
                      }}
                    >
                      <AlertTriangle size={18} style={{ flexShrink: 0 }} />
                      <div>
                        <span style={{ fontWeight: 700 }}>{warning.type}:</span> {warning.message}
                      </div>
                    </div>
                  ))
                ) : (
                  <div style={{ 
                    background: 'rgba(16,185,129,0.08)',
                    border: '1px solid rgba(16,185,129,0.2)',
                    padding: '12px',
                    borderRadius: '8px',
                    fontSize: '12px',
                    color: '#10b981',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px'
                  }}>
                    <CheckCircle2 size={16} />
                    <span>Camera ingestion feeds active and synced.</span>
                  </div>
                )}
                
              </div>
            ) : (
              <p style={{ color: '#9ca3af', fontSize: '13px' }}>Connecting to health services...</p>
            )}
          </div>

        </div>

      </div>

    </div>
  );
}

export default App;
