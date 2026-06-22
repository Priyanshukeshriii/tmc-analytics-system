import React, { useEffect, useRef } from 'react';
import type { HeatmapPoint } from '../types/dashboard';

interface TrafficHeatmapProps {
  data: HeatmapPoint[];
}

const TrafficHeatmap: React.FC<TrafficHeatmapProps> = ({ data }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;

    // Clear canvas
    ctx.clearRect(0, 0, width, height);

    // Draw dark layout grid
    ctx.strokeStyle = 'rgba(51, 65, 85, 0.2)';
    ctx.lineWidth = 1;
    const gridSize = 40;
    for (let x = 0; x < width; x += gridSize) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
      ctx.stroke();
    }
    for (let y = 0; y < height; y += gridSize) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(width, y);
      ctx.stroke();
    }

    // Draw stylized intersection lanes schematic
    ctx.fillStyle = 'rgba(30, 41, 59, 0.4)';
    // Horizontal lane
    ctx.fillRect(0, 100, width, 100);
    // Vertical lane
    ctx.fillRect(150, 0, 140, height);

    ctx.strokeStyle = 'rgba(71, 85, 105, 0.4)';
    ctx.lineWidth = 2;
    ctx.setLineDash([10, 10]);
    // Lane markings
    ctx.beginPath();
    ctx.moveTo(0, 150);
    ctx.lineTo(width, 150);
    ctx.moveTo(220, 0);
    ctx.lineTo(220, height);
    ctx.stroke();
    ctx.setLineDash([]);

    // Draw zone indicator text labels
    ctx.font = 'bold 11px system-ui, -apple-system, sans-serif';
    ctx.fillStyle = '#64748b';
    ctx.textAlign = 'center';
    ctx.fillText('ENTRY ZONE', 220, height - 30);
    ctx.fillText('EXIT STRAIGHT', 220, 40);
    ctx.fillText('EXIT LEFT', 40, 70);
    ctx.fillText('EXIT RIGHT', width - 50, 70);

    // Render heatmap density points
    data.forEach((point) => {
      const { x, y, value } = point;
      
      // Map points safely inside canvas boundary
      const mapX = (x / 640) * width;
      const mapY = (y / 480) * height;

      // Draw glowing gradient sphere
      const radius = 22 * (value || 1);
      const gradient = ctx.createRadialGradient(mapX, mapY, 2, mapX, mapY, radius);

      // Color scheme based on density: Sky Blue (low) -> Indigo (med) -> Pink/Rose (high)
      if (value > 3) {
        gradient.addColorStop(0, 'rgba(244, 114, 182, 0.5)'); // Neon pink
        gradient.addColorStop(0.5, 'rgba(129, 140, 248, 0.25)'); // Indigo
        gradient.addColorStop(1, 'rgba(244, 114, 182, 0)');
      } else {
        gradient.addColorStop(0, 'rgba(56, 189, 248, 0.45)'); // Sky blue
        gradient.addColorStop(0.5, 'rgba(56, 189, 248, 0.15)');
        gradient.addColorStop(1, 'rgba(56, 189, 248, 0)');
      }

      ctx.fillStyle = gradient;
      ctx.beginPath();
      ctx.arc(mapX, mapY, radius, 0, Math.PI * 2);
      ctx.fill();
    });

    // Overlay light grid outline
    ctx.strokeStyle = 'rgba(71, 85, 105, 0.15)';
    ctx.lineWidth = 1;
    ctx.strokeRect(0, 0, width, height);

  }, [data]);

  return (
    <div className="flex flex-col items-center justify-center h-full w-full">
      <div className="relative border border-slate-700/40 rounded-xl overflow-hidden bg-slate-950/80 shadow-inner w-full max-w-lg aspect-[4/3]">
        <canvas
          ref={canvasRef}
          width={400}
          height={300}
          className="w-full h-full object-cover block"
        />
        {/* Heatmap overlay legends */}
        <div className="absolute bottom-2 right-2 flex gap-4 px-3 py-1 bg-slate-900/80 border border-slate-700/50 backdrop-blur rounded-md text-[10px] text-slate-400">
          <div className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-primary/70 shadow-[0_0_8px_rgba(56,189,248,0.7)]"></span>
            <span>Normal</span>
          </div>
          <div className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-accent/70 shadow-[0_0_8px_rgba(244,114,182,0.7)]"></span>
            <span>Congested</span>
          </div>
        </div>
      </div>
    </div>
  );
};

export default TrafficHeatmap;
