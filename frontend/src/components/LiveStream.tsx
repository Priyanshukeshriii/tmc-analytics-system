import React from 'react';
import { Camera, Radio } from 'lucide-react';

interface LiveStreamProps {
  streamUrl?: string;
  isLive?: boolean;
}

const LiveStream: React.FC<LiveStreamProps> = ({ streamUrl, isLive = true }) => {
  return (
    <div className="glass-panel overflow-hidden relative group">
      {/* Header Overlay */}
      <div className="absolute top-0 left-0 right-0 p-4 bg-gradient-to-b from-black/80 to-transparent z-10 flex justify-between items-center">
        <div className="flex items-center gap-2">
          <Camera className="w-5 h-5 text-slate-300" />
          <span className="font-medium text-slate-200">Main Intersection - Cam 01</span>
        </div>
        {isLive && (
          <div className="flex items-center gap-2 px-3 py-1 bg-red-500/20 border border-red-500/50 rounded-full">
            <span className="relative flex h-3 w-3">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-3 w-3 bg-red-500"></span>
            </span>
            <span className="text-red-400 text-xs font-bold tracking-widest uppercase">Live</span>
          </div>
        )}
      </div>

      {/* Video Content */}
      <div className="w-full aspect-video bg-slate-900 flex items-center justify-center relative">
        {streamUrl ? (
          <img 
            src={streamUrl} 
            alt="Live Stream" 
            className="w-full h-full object-cover"
          />
        ) : (
          <div className="text-center">
            <Radio className="w-16 h-16 text-slate-600 mx-auto mb-4 animate-pulse" />
            <p className="text-slate-500 font-medium">Awaiting Video Stream Connection...</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default LiveStream;
