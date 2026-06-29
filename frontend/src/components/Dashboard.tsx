import React, { useState, useEffect, useRef } from 'react';
import {
  Upload,
  Play,
  Pause,
  Square,
  Volume2,
  VolumeX,
  Activity,
  FileSpreadsheet,
  FileText,
  Clock,
  ArrowUp,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  RefreshCw,
  AlertTriangle,
  PlaySquare,
  Compass,
  CheckCircle2,
  Radio,
  FileUp
} from 'lucide-react';
import StatCard from './StatCard';
import VehicleChart from './VehicleChart';
import TrafficHeatmap from './TrafficHeatmap';
import { useVideoAnalysis } from '../hooks/useVideoAnalysis';
import { getOriginalVideoUrl, getProcessedVideoUrl } from '../services/api';

const roundOne = (num: number) => Math.round(num * 10) / 10;

const Dashboard: React.FC = () => {
  // Hook for video workflow management
  const {
    status,
    uploadProgress,
    metadata,
    progress,
    analytics,
    error,
    handleUpload,
    handleStartAnalysis,
    handleExport,
    handleReset
  } = useVideoAnalysis();

  // Local state for layout and clocks
  const [currentTimeStr, setCurrentTimeStr] = useState('');
  const [isConnected, setIsConnected] = useState(false);
  const [liveEvents, setLiveEvents] = useState<any[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  
  // New Single Direction Feature States
  const [analysisMode, setAnalysisMode] = useState("all");
  const [targetDirection, setTargetDirection] = useState("southbound");

  // Synchronized Player State
  const originalVideoRef = useRef<HTMLVideoElement>(null);
  const processedVideoRef = useRef<HTMLVideoElement>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playerTime, setPlayerTime] = useState(0);
  const [playerDuration, setPlayerDuration] = useState(0);
  const [volume, setVolume] = useState(1);
  const [isMuted, setIsMuted] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState(1);

  // Live aggregated counts state (accumulated from websockets during processing)
  const [aggregatedLiveCounts, setAggregatedLiveCounts] = useState({
    counts: { total: 0, car: 0, bike: 0, truck: 0, bus: 0, auto_rickshaw: 0 },
    directions: [] as any[],
    movements: [] as any[],
    speed: { average_speed: 0, max_speed: 0, min_speed: 0 }
  });

  // Local Clock
  useEffect(() => {
    const updateTime = () => {
      setCurrentTimeStr(new Date().toLocaleTimeString());
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  // WebSocket Live Detections Connection
  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//localhost:8000/api/v1/ws/live`;
    let ws: WebSocket;

    const connectWs = () => {
      ws = new WebSocket(wsUrl);
      ws.onopen = () => setIsConnected(true);
      ws.onclose = () => {
        setIsConnected(false);
        setTimeout(connectWs, 3000); // Reconnect
      };
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === 'NEW_EVENT' && data.data) {
            const newEvent = data.data;
            // Only record live event if it belongs to the active video run
            if (metadata && newEvent.camera_id === metadata.video_id) {
              setLiveEvents((prev) => [...prev, newEvent]);
            }
          }
        } catch (e) {
          // Keepalive or ping
        }
      };
    };

    connectWs();
    return () => {
      ws?.close();
    };
  }, [metadata]);

  // Reset live state when video changes or runs again
  useEffect(() => {
    if (status === 'idle' || status === 'uploading' || status === 'uploaded') {
      setLiveEvents([]);
      setAggregatedLiveCounts({
        counts: { total: 0, car: 0, bike: 0, truck: 0, bus: 0, auto_rickshaw: 0 },
        directions: [],
        movements: [],
        speed: { average_speed: 0, max_speed: 0, min_speed: 0 }
      });
      setIsPlaying(false);
      setPlayerTime(0);
      setPlayerDuration(0);
    }
  }, [status]);

  // Sync Live WebSocket events to local aggregates
  useEffect(() => {
    if (status === 'processing' || status === 'queued') {
      const counts = { total: 0, car: 0, bike: 0, truck: 0, bus: 0, auto_rickshaw: 0 };
      const directions = { Northbound: 0, Southbound: 0, Eastbound: 0, Westbound: 0 };
      const scatsMovements: Record<string, number> = {};
      const speeds: number[] = [];

      liveEvents.forEach((e) => {
        const grp = e.vehicle_group?.toLowerCase();
        if (grp in counts) {
          counts[grp as keyof typeof counts]++;
        }
        counts.total++;

        // Aggregate by bound_direction (approach)
        const boundDir = e.bound_direction || e.direction;
        if (boundDir && boundDir in directions) {
          directions[boundDir as keyof typeof directions]++;
        }

        // SCATS movement: "Southbound Left", "Northbound Straight", etc.
        const movement = e.movement;
        if (boundDir && movement) {
          const scatsLabel = `${boundDir} ${movement}`;
          scatsMovements[scatsLabel] = (scatsMovements[scatsLabel] || 0) + 1;
        }

        if (e.speed) {
          speeds.push(e.speed);
        }
      });

      setAggregatedLiveCounts({
        counts,
        directions: Object.entries(directions).map(([d, c]) => ({
          direction: d,
          count: c,
          percentage: counts.total > 0 ? roundOne((c / counts.total) * 100) : 0
        })),
        movements: Object.entries(scatsMovements).map(([label, c]) => ({
          movement: label,
          count: c,
          percentage: counts.total > 0 ? roundOne((c / counts.total) * 100) : 0
        })),
        speed: {
          average_speed: speeds.length > 0 ? roundOne(speeds.reduce((a, b) => a + b, 0) / speeds.length) : 0,
          max_speed: speeds.length > 0 ? Math.max(...speeds) : 0,
          min_speed: speeds.length > 0 ? Math.min(...speeds) : 0
        }
      });
    }
  }, [liveEvents, status]);

  // Synchronized Player Engine Handlers
  const handlePlayToggle = () => {
    const nextPlaying = !isPlaying;
    setIsPlaying(nextPlaying);
    if (nextPlaying) {
      originalVideoRef.current?.play();
      processedVideoRef.current?.play();
    } else {
      originalVideoRef.current?.pause();
      processedVideoRef.current?.pause();
    }
  };

  const handleStopPlayer = () => {
    setIsPlaying(false);
    if (originalVideoRef.current) {
      originalVideoRef.current.pause();
      originalVideoRef.current.currentTime = 0;
    }
    if (processedVideoRef.current) {
      processedVideoRef.current.pause();
      processedVideoRef.current.currentTime = 0;
    }
    setPlayerTime(0);
  };

  const handlePlayerSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
    const timeVal = parseFloat(e.target.value);
    setPlayerTime(timeVal);
    if (originalVideoRef.current) originalVideoRef.current.currentTime = timeVal;
    if (processedVideoRef.current) processedVideoRef.current.currentTime = timeVal;
  };

  const handleSpeedRateChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const speedVal = parseFloat(e.target.value);
    setPlaybackSpeed(speedVal);
    if (originalVideoRef.current) originalVideoRef.current.playbackRate = speedVal;
    if (processedVideoRef.current) processedVideoRef.current.playbackRate = speedVal;
  };

  const handlePlayerVolume = (e: React.ChangeEvent<HTMLInputElement>) => {
    const volVal = parseFloat(e.target.value);
    setVolume(volVal);
    setIsMuted(volVal === 0);
    if (originalVideoRef.current) {
      originalVideoRef.current.volume = volVal;
      originalVideoRef.current.muted = volVal === 0;
    }
    if (processedVideoRef.current) {
      processedVideoRef.current.volume = volVal;
      processedVideoRef.current.muted = volVal === 0;
    }
  };

  const handlePlayerMuteToggle = () => {
    const nextMute = !isMuted;
    setIsMuted(nextMute);
    if (originalVideoRef.current) originalVideoRef.current.muted = nextMute;
    if (processedVideoRef.current) processedVideoRef.current.muted = nextMute;
  };

  const handleOriginalTimeUpdate = () => {
    if (originalVideoRef.current) {
      setPlayerTime(originalVideoRef.current.currentTime);
    }
  };

  const handleOriginalLoadedMetadata = () => {
    if (originalVideoRef.current) {
      setPlayerDuration(originalVideoRef.current.duration);
    }
  };

  const formatTime = (seconds: number) => {
    if (isNaN(seconds)) return '0:00';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
  };

  // Drag and drop handlers
  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleUpload(e.dataTransfer.files[0], analysisMode, targetDirection);
    }
  };

  // Derived Analytics States (Hybrid - uses static analytics after finish, websockets during run)
  const currentCounts = analytics ? analytics.vehicle_counts : aggregatedLiveCounts.counts;
  const currentDirections = analytics ? analytics.direction_analysis : aggregatedLiveCounts.directions;
  const currentMovements = analytics ? analytics.movement_analysis : aggregatedLiveCounts.movements;
  const currentSpeed = analytics ? analytics.speed_analysis : aggregatedLiveCounts.speed;
  const currentSummary = analytics ? analytics.summary : {
    total_vehicles: aggregatedLiveCounts.counts.total,
    peak_traffic_time: 'N/A',
    average_speed: aggregatedLiveCounts.speed.average_speed,
    most_common_movement: 'N/A',
    congestion_level: 'Low'
  };

  return (
    <div className="min-h-screen text-slate-100 flex flex-col font-sans">
      {/* HEADER */}
      <header className="border-b border-slate-800 bg-slate-950/80 backdrop-blur-md px-6 py-4 flex flex-wrap gap-4 items-center justify-between sticky top-0 z-40">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-primary to-indigo-600 flex items-center justify-center shadow-[0_0_15px_rgba(56,189,248,0.3)]">
            <Compass className="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-black text-white tracking-wide">
              TRAFFIC MOVEMENT ANALYSIS SYSTEM
            </h1>
            <p className="text-xs font-semibold text-slate-400">
              High-Precision Turning Count Dashboard
              {metadata?.analysis_mode === 'single' ? (
                <span className="ml-2 px-2 py-0.5 bg-indigo-500/20 text-indigo-300 rounded border border-indigo-500/30">
                  {metadata.target_direction?.toUpperCase()} ONLY
                </span>
              ) : metadata ? (
                <span className="ml-2 px-2 py-0.5 bg-slate-800 text-slate-300 rounded border border-slate-700">
                  ALL DIRECTIONS
                </span>
              ) : null}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-4 flex-wrap">
          {/* File name display */}
          {metadata && (
            <div className="px-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-800 text-xs font-mono text-primary flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
              {metadata.filename}
            </div>
          )}

          {/* Connection status */}
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-900 border border-slate-800/80 text-xs font-semibold">
            <span className={`w-2 h-2 rounded-full ${isConnected ? 'bg-green-500 shadow-[0_0_8px_rgba(34,197,94,0.6)]' : 'bg-red-500 animate-ping'}`} />
            <span className="text-slate-300">{isConnected ? 'Server Connected' : 'Connecting Server...'}</span>
          </div>

          {/* Status badge */}
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-900 border border-slate-800/80 text-xs font-semibold">
            <span className="text-slate-400">Processing Status:</span>
            <span className={`capitalize font-bold ${
              status === 'completed' ? 'text-green-400' :
              status === 'processing' ? 'text-primary animate-pulse' :
              status === 'failed' ? 'text-red-400' : 'text-slate-400'
            }`}>
              {status === 'idle' ? 'Awaiting Upload' : status}
            </span>
          </div>

          {/* Clock */}
          <div className="text-sm font-bold text-slate-400 font-mono flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/60">
            <Clock className="w-4 h-4 text-slate-500" />
            {currentTimeStr}
          </div>
        </div>
      </header>

      {/* DASHBOARD LAYOUT GRID */}
      <main className="flex-1 p-6 grid grid-cols-1 xl:grid-cols-4 gap-6 overflow-auto max-w-[1600px] mx-auto w-full">
        
        {/* COLUMN 1: LEFT SIDEBAR (Controls, Upload, Status) */}
        <section className="space-y-6 flex flex-col col-span-1">
          {/* UPLOAD CARD */}
          <div 
            className={`glass-panel p-6 border-2 transition-all duration-300 ${
              isDragging ? 'border-primary/80 bg-primary/5 shadow-[0_0_20px_rgba(56,189,248,0.2)]' : 'border-slate-800'
            }`}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
          >
            <h3 className="text-sm font-bold text-white tracking-wider uppercase mb-4 flex items-center gap-2">
              <FileUp className="w-4.5 h-4.5 text-primary" />
              Upload Source
            </h3>
            
            {/* Analysis Options */}
            {(status === 'idle' || status === 'uploading') && (
              <div className="mb-4 space-y-3 p-3 bg-slate-950/40 rounded-xl border border-slate-800">
                <div>
                  <label className="block text-xs font-semibold text-slate-400 mb-1">Analysis Mode</label>
                  <select 
                    value={analysisMode} 
                    onChange={(e) => setAnalysisMode(e.target.value)}
                    className="w-full bg-slate-900 border border-slate-700 text-slate-200 text-sm rounded-lg p-2 outline-none focus:border-primary transition-colors"
                  >
                    <option value="all">Analyze All Directions</option>
                    <option value="single">Analyze Single Direction</option>
                  </select>
                </div>
                
                {analysisMode === "single" && (
                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Select Direction</label>
                    <select 
                      value={targetDirection} 
                      onChange={(e) => setTargetDirection(e.target.value)}
                      className="w-full bg-slate-900 border border-slate-700 text-slate-200 text-sm rounded-lg p-2 outline-none focus:border-primary transition-colors"
                    >
                      <option value="northbound">Northbound (Vehicles entering from South)</option>
                      <option value="southbound">Southbound (Vehiclesentering from North)</option>
                      <option value="eastbound">Eastbound (Vehicles entering from West)</option>
                      <option value="westbound">Westbound (Vehicles entering from East)</option>
                    </select>
                  </div>
                )}
              </div>
            )}

            {status === 'idle' || status === 'uploading' ? (
              <div className="flex flex-col items-center justify-center border border-dashed border-slate-700/60 rounded-xl py-8 px-4 bg-slate-950/40 text-center relative group">
                <input 
                  type="file" 
                  accept=".mp4,.avi,.mov,.mkv" 
                  onChange={(e) => e.target.files && handleUpload(e.target.files[0], analysisMode, targetDirection)}
                  className="absolute inset-0 opacity-0 cursor-pointer w-full h-full z-10"
                />
                <Upload className="w-10 h-10 text-slate-500 group-hover:text-primary transition-colors duration-300 mb-3 animate-pulse" />
                <p className="text-xs text-slate-300 font-medium mb-1">
                  Drag & Drop Video Here
                </p>
                <p className="text-[10px] text-slate-500 mb-4">
                  Supports MP4, AVI, MOV, MKV
                </p>
                <button className="px-4 py-1.5 rounded-lg bg-slate-800 text-xs font-bold text-slate-200 border border-slate-700 hover:bg-slate-700 hover:text-white transition-all duration-300">
                  Browse File
                </button>
              </div>
            ) : (
              <div className="bg-slate-950/40 border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-400">File:</span>
                  <span className="font-mono text-slate-200 font-bold truncate max-w-[150px]">{metadata?.filename}</span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-400">Duration:</span>
                  <span className="font-mono text-slate-200">{metadata?.duration}s</span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-400">Dimensions:</span>
                  <span className="font-mono text-slate-200">{metadata?.width}x{metadata?.height}</span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-400">Frames:</span>
                  <span className="font-mono text-slate-200">{metadata?.total_frames}</span>
                </div>
              </div>
            )}

            {/* Upload Progress */}
            {status === 'uploading' && (
              <div className="mt-4 space-y-1.5">
                <div className="flex justify-between text-[11px] font-semibold text-slate-400">
                  <span>Uploading to server...</span>
                  <span>{uploadProgress}%</span>
                </div>
                <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div 
                    className="h-full bg-gradient-to-r from-primary to-indigo-500 shadow-[0_0_8px_rgba(56,189,248,0.7)] transition-all duration-200"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
              </div>
            )}

            {/* Actions panel */}
            <div className="mt-4 flex gap-2">
              {status === 'uploaded' && (
                <button 
                  onClick={handleStartAnalysis}
                  className="flex-1 py-2 rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary/90 hover:to-indigo-600/90 text-slate-950 font-extrabold text-xs tracking-wider uppercase shadow-[0_0_15px_rgba(56,189,248,0.25)] hover:shadow-[0_0_20px_rgba(56,189,248,0.4)] transition-all duration-300"
                >
                  Analyze Video
                </button>
              )}
              {status !== 'idle' && (
                <button 
                  onClick={handleReset}
                  className="px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 hover:bg-slate-800 text-xs font-bold text-slate-400 hover:text-white transition-colors duration-300"
                  title="Clear Video Source"
                >
                  Cancel
                </button>
              )}
            </div>
          </div>

          {/* RUNTIME PROCESSING METRICS PROGRESS */}
          {(status === 'processing' || status === 'queued' || status === 'completed') && progress && (
            <div className="glass-panel p-6 border border-slate-800 space-y-4">
              <h3 className="text-sm font-bold text-white tracking-wider uppercase flex items-center justify-between">
                <span>CV Processing Progress</span>
                {status === 'processing' && <RefreshCw className="w-3.5 h-3.5 text-primary animate-spin" />}
                {status === 'completed' && <CheckCircle2 className="w-4 h-4 text-green-400" />}
              </h3>

              <div className="grid grid-cols-2 gap-4 text-xs">
                <div className="bg-slate-950/40 p-2.5 rounded-lg border border-slate-800/80">
                  <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider block">Frames Processed</span>
                  <span className="text-sm font-bold text-slate-200 font-mono">{progress.frames_processed} / {progress.total_frames}</span>
                </div>
                <div className="bg-slate-950/40 p-2.5 rounded-lg border border-slate-800/80">
                  <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider block">Processing Speed</span>
                  <span className="text-sm font-bold text-slate-200 font-mono">{progress.fps} FPS</span>
                </div>
                <div className="bg-slate-950/40 p-2.5 rounded-lg border border-slate-800/80 col-span-2">
                  <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider block">Time Remaining (ETA)</span>
                  <span className="text-sm font-bold text-slate-200 font-mono">{status === 'completed' ? '0.0s' : `${progress.eta}s`}</span>
                </div>
              </div>

              {/* Progress bar */}
              <div className="space-y-1.5">
                <div className="w-full h-2 rounded-full bg-slate-950 overflow-hidden relative border border-slate-800">
                  <div 
                    className="h-full bg-gradient-to-r from-primary via-indigo-500 to-accent animate-pulse shadow-[0_0_12px_rgba(56,189,248,0.8)] transition-all duration-300"
                    style={{ width: `${progress.total_frames > 0 ? (progress.frames_processed / progress.total_frames) * 100 : 0}%` }}
                  />
                </div>
                <div className="flex justify-between text-[10px] text-slate-500 font-bold">
                  <span>PROGRESS</span>
                  <span>{progress.total_frames > 0 ? Math.round((progress.frames_processed / progress.total_frames) * 100) : 0}%</span>
                </div>
              </div>
            </div>
          )}

          {/* REPORT EXPORTS CARD */}
          {status === 'completed' && (
            <div className="glass-panel p-6 border border-slate-800">
              <h3 className="text-sm font-bold text-white tracking-wider uppercase mb-4 flex items-center gap-2">
                <FileText className="w-4.5 h-4.5 text-primary" />
                Export Reports
              </h3>
              <div className="grid grid-cols-3 gap-2">
                <button 
                  onClick={() => handleExport('csv')}
                  className="py-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:bg-slate-800 hover:border-slate-700/80 flex flex-col items-center justify-center gap-1 group transition-all duration-300"
                >
                  <FileSpreadsheet className="w-5 h-5 text-green-400 group-hover:scale-110 transition-transform duration-300" />
                  <span className="text-[10px] font-bold text-slate-400">CSV</span>
                </button>
                <button 
                  onClick={() => handleExport('excel')}
                  className="py-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:bg-slate-800 hover:border-slate-700/80 flex flex-col items-center justify-center gap-1 group transition-all duration-300"
                >
                  <FileSpreadsheet className="w-5 h-5 text-blue-400 group-hover:scale-110 transition-transform duration-300" />
                  <span className="text-[10px] font-bold text-slate-400">Excel</span>
                </button>
                <button 
                  onClick={() => handleExport('pdf')}
                  className="py-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:bg-slate-800 hover:border-slate-700/80 flex flex-col items-center justify-center gap-1 group transition-all duration-300"
                >
                  <FileText className="w-5 h-5 text-accent group-hover:scale-110 transition-transform duration-300" />
                  <span className="text-[10px] font-bold text-slate-400">PDF</span>
                </button>
              </div>
            </div>
          )}

          {/* SUMMARY REPORT CARD */}
          {(status === 'processing' || status === 'completed') && (
            <div className="glass-panel p-6 border border-slate-800 space-y-3.5">
              <h3 className="text-sm font-bold text-white tracking-wider uppercase flex items-center gap-2">
                <Compass className="w-4.5 h-4.5 text-primary" />
                Summary Report
              </h3>
              <div className="space-y-2.5 text-xs">
                <div className="flex justify-between items-center py-1.5 border-b border-slate-800/40">
                  <span className="text-slate-400 font-semibold">Total Tallied:</span>
                  <span className="font-extrabold text-slate-100">{currentSummary.total_vehicles}</span>
                </div>
                <div className="flex justify-between items-center py-1.5 border-b border-slate-800/40">
                  <span className="text-slate-400 font-semibold">Peak Hour:</span>
                  <span className="font-bold text-slate-100 font-mono">{currentSummary.peak_traffic_time}</span>
                </div>
                <div className="flex justify-between items-center py-1.5 border-b border-slate-800/40">
                  <span className="text-slate-400 font-semibold">Average Speed:</span>
                  <span className="font-bold text-slate-100 font-mono">{currentSummary.average_speed} km/h</span>
                </div>
                <div className="flex justify-between items-center py-1.5 border-b border-slate-800/40">
                  <span className="text-slate-400 font-semibold">Top Movement:</span>
                  <span className="font-bold text-primary">{currentSummary.most_common_movement}</span>
                </div>
                <div className="flex justify-between items-center py-1.5">
                  <span className="text-slate-400 font-semibold">Congestion Level:</span>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase tracking-wider ${
                    currentSummary.congestion_level === 'High' ? 'bg-red-950 text-red-400 border border-red-800/30' :
                    currentSummary.congestion_level === 'Moderate' ? 'bg-amber-950 text-amber-400 border border-amber-800/30' :
                    'bg-green-950 text-green-400 border border-green-800/30'
                  }`}>
                    {currentSummary.congestion_level}
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Errors Display */}
          {error && (
            <div className="p-4 rounded-xl bg-red-950/40 border border-red-900/50 text-xs text-red-300 flex gap-2.5">
              <AlertTriangle className="w-5 h-5 text-red-400 shrink-0" />
              <div>
                <span className="font-bold block">Execution Error</span>
                <span>{error}</span>
              </div>
            </div>
          )}
        </section>

        {/* COLUMN 2 & 3: CENTER MAIN CONTENT (Video panels, charts, heatmap) */}
        <section className="space-y-6 lg:col-span-2">
          {/* TWIN VIDEO FEED PANELS */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* PANEL A: ORIGINAL VIDEO */}
            <div className="glass-panel overflow-hidden border border-slate-800 flex flex-col group relative">
              <div className="absolute top-0 left-0 right-0 p-4 bg-gradient-to-b from-black/85 via-black/40 to-transparent z-10 flex justify-between items-center">
                <div className="flex items-center gap-2">
                  <PlaySquare className="w-4 h-4 text-primary" />
                  <span className="text-xs font-bold text-slate-200 tracking-wide uppercase">Original Video Feed</span>
                </div>
                <div className="text-[10px] font-bold px-2 py-0.5 rounded bg-slate-900/80 border border-slate-800 text-slate-400 uppercase tracking-widest">
                  Raw Source
                </div>
              </div>

              <div className="bg-slate-950 aspect-video w-full flex items-center justify-center relative overflow-hidden">
                {metadata ? (
                  <video 
                    ref={originalVideoRef}
                    src={getOriginalVideoUrl(metadata.video_id)}
                    onTimeUpdate={handleOriginalTimeUpdate}
                    onLoadedMetadata={handleOriginalLoadedMetadata}
                    className="w-full h-full object-cover block"
                    playsInline
                  />
                ) : (
                  <div className="text-center p-6">
                    <Radio className="w-12 h-12 text-slate-700 mx-auto mb-3 animate-pulse" />
                    <p className="text-xs text-slate-500 font-bold">Awaiting Upload Source File</p>
                  </div>
                )}
              </div>
            </div>

            {/* PANEL B: PROCESSED VIDEO */}
            <div className="glass-panel overflow-hidden border border-slate-800 flex flex-col group relative">
              <div className="absolute top-0 left-0 right-0 p-4 bg-gradient-to-b from-black/85 via-black/40 to-transparent z-10 flex justify-between items-center">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-accent" />
                  <span className="text-xs font-bold text-slate-200 tracking-wide uppercase">Processed Video Feed</span>
                </div>
                <div className="flex items-center gap-1 px-2 py-0.5 rounded bg-red-950/80 border border-red-900/40 text-[9px] font-black text-red-400 uppercase tracking-widest">
                  <span className="w-1.5 h-1.5 rounded-full bg-red-500 animate-ping" />
                  Annotated
                </div>
              </div>

              <div className="bg-slate-950 aspect-video w-full flex items-center justify-center relative overflow-hidden">
                {status === 'completed' && metadata ? (
                  <video 
                    ref={processedVideoRef}
                    src={getProcessedVideoUrl(metadata.video_id)}
                    className="w-full h-full object-cover block"
                    playsInline
                  />
                ) : status === 'processing' || status === 'queued' ? (
                  <div className="text-center p-6 space-y-3">
                    <RefreshCw className="w-10 h-10 text-primary mx-auto animate-spin" />
                    <p className="text-xs text-slate-400 font-bold tracking-wide">Annotating stream frames...</p>
                    <p className="text-[10px] text-slate-500 font-mono">Detections will display here on completion</p>
                  </div>
                ) : (
                  <div className="text-center p-6">
                    <Radio className="w-12 h-12 text-slate-700 mx-auto mb-3" />
                    <p className="text-xs text-slate-500 font-bold">Awaiting Analysis Pipeline Execution</p>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* SYNCHRONIZED PLAYER BAR CONTROLS */}
          {metadata && (
            <div className="glass-panel px-6 py-4 border border-slate-800 flex flex-wrap gap-4 items-center justify-between">
              {/* Play buttons */}
              <div className="flex items-center gap-3">
                <button 
                  onClick={handlePlayToggle}
                  disabled={status !== 'completed'}
                  className={`p-2.5 rounded-xl border border-slate-700/50 hover:bg-slate-800 transition-colors shrink-0 disabled:opacity-30 disabled:pointer-events-none ${isPlaying ? 'text-accent' : 'text-primary'}`}
                  title={isPlaying ? 'Pause' : 'Play Synchronized'}
                >
                  {isPlaying ? <Pause className="w-5 h-5 fill-current" /> : <Play className="w-5 h-5 fill-current" />}
                </button>
                <button 
                  onClick={handleStopPlayer}
                  disabled={status !== 'completed'}
                  className="p-2.5 rounded-xl border border-slate-700/50 hover:bg-slate-800 transition-colors shrink-0 disabled:opacity-30 disabled:pointer-events-none text-slate-400 hover:text-white"
                  title="Stop"
                >
                  <Square className="w-5 h-5 fill-current" />
                </button>

                {/* Timeline Duration */}
                <div className="text-xs text-slate-400 font-mono select-none font-semibold">
                  {formatTime(playerTime)} <span className="text-slate-600">/</span> {formatTime(playerDuration)}
                </div>
              </div>

              {/* Seek Slider bar */}
              <div className="flex-1 min-w-[200px] flex items-center px-4">
                <input 
                  type="range"
                  min={0}
                  max={playerDuration || 0}
                  step={0.05}
                  value={playerTime}
                  onChange={handlePlayerSeek}
                  disabled={status !== 'completed'}
                  className="w-full h-1.5 rounded-lg bg-slate-800 accent-primary outline-none cursor-pointer disabled:opacity-35"
                />
              </div>

              {/* Speeds and Volume controls */}
              <div className="flex items-center gap-4">
                {/* Volume slider */}
                <div className="flex items-center gap-2">
                  <button 
                    onClick={handlePlayerMuteToggle}
                    disabled={status !== 'completed'}
                    className="text-slate-400 hover:text-white transition-colors disabled:opacity-30"
                  >
                    {isMuted ? <VolumeX className="w-4.5 h-4.5" /> : <Volume2 className="w-4.5 h-4.5" />}
                  </button>
                  <input 
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    value={isMuted ? 0 : volume}
                    onChange={handlePlayerVolume}
                    disabled={status !== 'completed'}
                    className="w-16 h-1 rounded-lg bg-slate-800 accent-primary outline-none disabled:opacity-35"
                  />
                </div>

                {/* Playback speed selector */}
                <div className="flex items-center gap-1.5">
                  <span className="text-[10px] font-bold text-slate-500 uppercase">Speed:</span>
                  <select 
                    value={playbackSpeed}
                    onChange={handleSpeedRateChange}
                    disabled={status !== 'completed'}
                    className="bg-slate-900 border border-slate-800 rounded-lg px-2 py-1 text-xs text-slate-300 outline-none font-bold cursor-pointer disabled:opacity-35"
                  >
                    <option value={0.5}>0.5x</option>
                    <option value={1}>1.0x</option>
                    <option value={1.5}>1.5x</option>
                    <option value={2}>2.0x</option>
                  </select>
                </div>
              </div>
            </div>
          )}

          {/* LOWER ANALYTICS GRAPHS GRID (Timeline, donuts) */}
          <VehicleChart 
            timelineData={analytics ? analytics.timeline : []} 
            movementData={currentMovements}
            vehicleCounts={currentCounts}
          />
        </section>

        {/* COLUMN 4: RIGHT ANALYTICS PANEL (Real-time counts, speeds, directions) */}
        <section className="space-y-6 col-span-1">
          {/* VEHICLE COUNTS breakdown cards */}
          <div className="glass-panel p-6 border border-slate-800 space-y-4">
            <h3 className="text-sm font-bold text-white tracking-wider uppercase border-b border-slate-800/80 pb-3 flex items-center justify-between">
              <span>
                Vehicle Counts Tally
                {(analytics?.analysis_mode === 'single' || metadata?.analysis_mode === 'single') && (
                  <span className="ml-2 text-xs text-indigo-400 normal-case">
                    ({(analytics?.target_direction || metadata?.target_direction || 'Single').toUpperCase()} Direction)
                  </span>
                )}
              </span>
              <span className="px-2 py-0.5 rounded bg-primary/10 border border-primary/20 text-[10px] font-black text-primary font-mono tracking-wider">LIVE</span>
            </h3>

            <div className="space-y-3">
              <StatCard 
                title="Total Vehicles" 
                count={currentCounts.total} 
                icon={<Activity className="w-5 h-5" />}
                colorClass="text-primary"
              />
              <div className="grid grid-cols-2 gap-3">
                <div className="bg-slate-950/40 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
                  <div>
                    <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide">Cars</span>
                    <span className="text-lg font-black text-white block font-mono">{currentCounts.car}</span>
                  </div>
                  <span className="w-1.5 h-6 rounded bg-primary/60" />
                </div>
                <div className="bg-slate-950/40 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
                  <div>
                    <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide">Bikes</span>
                    <span className="text-lg font-black text-white block font-mono">{currentCounts.bike}</span>
                  </div>
                  <span className="w-1.5 h-6 rounded bg-emerald-400/60" />
                </div>
                <div className="bg-slate-950/40 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
                  <div>
                    <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide">Trucks</span>
                    <span className="text-lg font-black text-white block font-mono">{currentCounts.truck}</span>
                  </div>
                  <span className="w-1.5 h-6 rounded bg-indigo-400/60" />
                </div>
                <div className="bg-slate-950/40 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
                  <div>
                    <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide">Buses</span>
                    <span className="text-lg font-black text-white block font-mono">{currentCounts.bus}</span>
                  </div>
                  <span className="w-1.5 h-6 rounded bg-amber-400/60" />
                </div>
              </div>
              <div className="bg-slate-950/40 p-3 rounded-xl border border-slate-800 flex items-center justify-between">
                <div>
                  <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide">Auto Rickshaws</span>
                  <span className="text-lg font-black text-white block font-mono">{currentCounts.auto_rickshaw}</span>
                </div>
                <span className="w-1.5 h-6 rounded bg-pink-400/60" />
              </div>
            </div>
          </div>

          {/* DIRECTION ANALYSIS PERCENTAGES */}
          <div className="glass-panel p-6 border border-slate-800 space-y-4">
            <h3 className="text-sm font-bold text-white tracking-wider uppercase border-b border-slate-800/80 pb-3 flex items-center gap-2">
              <Compass className="w-4 h-4 text-primary" />
              Direction Analysis
            </h3>
            
            <div className="space-y-3.5">
              {currentDirections.length > 0 ? (
                (analytics?.analysis_mode === 'single' || metadata?.analysis_mode === 'single') ? (
                  // Show only target direction for single mode
                  (() => {
                    const target = (analytics?.target_direction || metadata?.target_direction || '').toLowerCase();
                    const item = currentDirections.find(d => d.direction.toLowerCase() === target) || { direction: target, count: currentCounts.total, percentage: 100 };
                    
                    return (
                      <div className="space-y-1">
                        <div className="flex justify-between text-xs font-semibold">
                          <span className="text-slate-400 capitalize">{item.direction}</span>
                          <span className="text-slate-200">{item.count} (100%)</span>
                        </div>
                        <div className="w-full h-1.5 rounded-full bg-slate-950 overflow-hidden relative border border-slate-900">
                          <div 
                            className="h-full bg-gradient-to-r from-primary to-indigo-500"
                            style={{ width: `100%` }}
                          />
                        </div>
                      </div>
                    );
                  })()
                ) : (
                  // Show all directions for all mode
                  currentDirections.map((item, idx) => (
                    <div key={idx} className="space-y-1">
                      <div className="flex justify-between text-xs font-semibold">
                        <span className="text-slate-400">{item.direction}</span>
                        <span className="text-slate-200">{item.count} ({item.percentage}%)</span>
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-slate-950 overflow-hidden relative border border-slate-900">
                        <div 
                          className="h-full bg-gradient-to-r from-primary to-indigo-500"
                          style={{ width: `${item.percentage}%` }}
                        />
                      </div>
                    </div>
                  ))
                )
              ) : (
                <p className="text-xs text-slate-500 italic py-4 text-center">Awaiting analysis pipeline...</p>
              )}
            </div>
          </div>

          {/* SCATS TURNING MOVEMENT ANALYSIS */}
          <div className="glass-panel p-6 border border-slate-800 space-y-4">
            <h3 className="text-sm font-bold text-white tracking-wider uppercase border-b border-slate-800/80 pb-3 flex items-center gap-2">
              <Activity className="w-4 h-4 text-accent" />
              Turning Movement Counts
            </h3>
            
            <div className="space-y-3">
              {currentMovements.length > 0 ? (
                (() => {
                  // Group movements by approach (Southbound, Northbound, etc.)
                  const approaches = ['Southbound', 'Northbound', 'Eastbound', 'Westbound'];
                  const approachColors: Record<string, string> = {
                    'Southbound': 'from-orange-500 to-red-500',
                    'Northbound': 'from-cyan-500 to-blue-500',
                    'Eastbound': 'from-purple-500 to-pink-500',
                    'Westbound': 'from-yellow-500 to-amber-500',
                  };
                  return approaches.map((approach) => {
                    const items = currentMovements.filter(m => m.movement.startsWith(approach));
                    const approachTotal = items.reduce((sum, i) => sum + i.count, 0);
                    if (approachTotal === 0 && !items.length) return null;
                    return (
                      <div key={approach} className="space-y-1.5">
                        <div className="flex justify-between items-center">
                          <span className="text-[10px] font-black text-slate-500 uppercase tracking-widest">{approach}</span>
                          <span className="text-[10px] font-bold text-slate-600">{approachTotal} total</span>
                        </div>
                        {items.map((item, idx) => {
                          const turnType = item.movement.replace(`${approach} `, '');
                          return (
                            <div key={idx} className="space-y-0.5 pl-2 border-l-2 border-slate-800">
                              <div className="flex justify-between text-xs font-semibold">
                                <span className="text-slate-400">{turnType}</span>
                                <span className="text-slate-200">{item.count} ({item.percentage}%)</span>
                              </div>
                              <div className="w-full h-1 rounded-full bg-slate-950 overflow-hidden relative border border-slate-900">
                                <div 
                                  className={`h-full bg-gradient-to-r ${approachColors[approach] || 'from-accent to-pink-600'}`}
                                  style={{ width: `${item.percentage}%` }}
                                />
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    );
                  });
                })()
              ) : (
                <p className="text-xs text-slate-500 italic py-4 text-center">Awaiting analysis pipeline...</p>
              )}
            </div>
          </div>

          {/* SPEED ANALYSIS VALUES */}
          <div className="glass-panel p-6 border border-slate-800 space-y-4">
            <h3 className="text-sm font-bold text-white tracking-wider uppercase border-b border-slate-800/80 pb-3 flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-400" />
              Speed Analysis (km/h)
            </h3>

            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="bg-slate-950/40 p-2.5 rounded-xl border border-slate-800">
                <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide block mb-1">Average</span>
                <span className="text-base font-black text-slate-200 font-mono">{currentSpeed.average_speed}</span>
              </div>
              <div className="bg-slate-950/40 p-2.5 rounded-xl border border-slate-800">
                <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide block mb-1">Maximum</span>
                <span className="text-base font-black text-slate-200 font-mono">{currentSpeed.max_speed}</span>
              </div>
              <div className="bg-slate-950/40 p-2.5 rounded-xl border border-slate-800">
                <span className="text-[9px] font-bold text-slate-500 uppercase tracking-wide block mb-1">Minimum</span>
                <span className="text-base font-black text-slate-200 font-mono">{currentSpeed.min_speed}</span>
              </div>
            </div>
          </div>

          {/* TRAFFIC DENSITY HEATMAP CANVAS PANEL */}
          <div className="glass-panel p-6 border border-slate-800 space-y-4">
            <h3 className="text-sm font-bold text-white tracking-wider uppercase border-b border-slate-800/80 pb-3 flex items-center gap-2">
              <Compass className="w-4 h-4 text-indigo-400" />
              Density Heatmap
            </h3>
            <TrafficHeatmap data={analytics ? analytics.heatmap : []} />
          </div>
        </section>

      </main>
    </div>
  );
};

export default Dashboard;
