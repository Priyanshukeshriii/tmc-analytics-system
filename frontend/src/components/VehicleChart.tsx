import React from 'react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  PieChart,
  Pie,
  Cell
} from 'recharts';
import type { TimelineDataPoint, MovementData, VehicleCounts } from '../types/dashboard';

interface VehicleChartProps {
  timelineData: TimelineDataPoint[];
  movementData: MovementData[];
  vehicleCounts: VehicleCounts;
}

// Neon color definitions matching Tailwind config
const COLORS = {
  blue: '#38bdf8',       // sky-400 (primary)
  indigo: '#818cf8',     // indigo-400 (secondary)
  pink: '#f472b6',       // pink-400 (accent)
  emerald: '#34d399',    // emerald-400
  amber: '#fbbf24',      // amber-400
  slate: '#64748b'       // slate-500
};

// Colors for SCATS movements (12 types: 4 approaches × 3 turns)
const MOVEMENT_COLORS = [
  '#f97316', '#ef4444', '#dc2626',  // Southbound: Straight, Left, Right
  '#06b6d4', '#3b82f6', '#1d4ed8',  // Northbound: Straight, Left, Right
  '#a855f7', '#ec4899', '#f43f5e',  // Eastbound: Straight, Left, Right
  '#eab308', '#f59e0b', '#d97706',  // Westbound: Straight, Left, Right
];

// Colors for vehicle types
const VEHICLE_COLORS = [
  COLORS.blue,    // Cars
  COLORS.emerald, // Bikes
  COLORS.indigo,  // Trucks
  COLORS.amber,   // Buses
  COLORS.pink     // Auto Rickshaws
];

const CustomTooltip = ({ active, payload, label }: any) => {
  if (active && payload && payload.length) {
    return (
      <div className="bg-slate-950/90 border border-slate-700/80 p-3 rounded-lg shadow-xl backdrop-blur-md">
        <p className="text-xs font-semibold text-slate-300 mb-1">{label}</p>
        {payload.map((item: any, index: number) => (
          <p key={index} className="text-sm font-bold" style={{ color: item.color || item.fill }}>
            {item.name}: {item.value}
          </p>
        ))}
      </div>
    );
  }
  return null;
};

const CustomPieTooltip = ({ active, payload }: any) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="bg-slate-950/90 border border-slate-700/80 p-3 rounded-lg shadow-xl backdrop-blur-md text-xs">
        <p className="font-bold text-white mb-1">{data.name}</p>
        <p className="font-semibold" style={{ color: payload[0].payload.fill }}>
          Count: {data.value} ({data.percentage}%)
        </p>
      </div>
    );
  }
  return null;
};

const VehicleChart: React.FC<VehicleChartProps> = ({
  timelineData,
  movementData,
  vehicleCounts
}) => {
  // Format vehicle counts into pie format
  const vehiclePieData = [
    { name: 'Cars', value: vehicleCounts.car },
    { name: 'Bikes', value: vehicleCounts.bike },
    { name: 'Trucks', value: vehicleCounts.truck },
    { name: 'Buses', value: vehicleCounts.bus },
    { name: 'Auto Rickshaws', value: vehicleCounts.auto_rickshaw }
  ].filter(item => item.value > 0);

  // If no data is available, populate placeholder values for a beautiful skeleton loader/state
  const finalVehiclePieData = vehiclePieData.length > 0 
    ? vehiclePieData.map((item, idx) => ({
        ...item,
        percentage: vehicleCounts.total > 0 ? Math.round((item.value / vehicleCounts.total) * 100) : 0
      }))
    : [
        { name: 'Cars', value: 0, percentage: 0 },
        { name: 'Bikes', value: 0, percentage: 0 },
        { name: 'Trucks', value: 0, percentage: 0 },
        { name: 'Buses', value: 0, percentage: 0 },
        { name: 'Auto Rickshaws', value: 0, percentage: 0 }
      ];

  // Format movement analysis into pie format
  const movementPieData = movementData.map(item => ({
    name: item.movement,
    value: item.count,
    percentage: item.percentage
  })).filter(item => item.value > 0);

  const finalMovementPieData = movementPieData.length > 0 ? movementPieData : [
    { name: 'SB Straight', value: 0, percentage: 0 },
    { name: 'NB Straight', value: 0, percentage: 0 },
    { name: 'EB Straight', value: 0, percentage: 0 },
    { name: 'WB Straight', value: 0, percentage: 0 }
  ];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      {/* 1. Timeline Chart - Takes 1/2 of width on large screens */}
      <div className="glass-panel p-6 lg:col-span-2 flex flex-col h-[350px]">
        <h3 className="text-base font-bold text-white mb-4 tracking-wide uppercase">
          Vehicle Count Timeline
        </h3>
        <div className="flex-1 w-full text-xs">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={timelineData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="colorCount" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={COLORS.blue} stopOpacity={0.8}/>
                  <stop offset="95%" stopColor={COLORS.blue} stopOpacity={0.1}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(51, 65, 85, 0.2)" />
              <XAxis 
                dataKey="time" 
                stroke={COLORS.slate} 
                tickLine={false}
              />
              <YAxis 
                stroke={COLORS.slate} 
                tickLine={false}
                allowDecimals={false}
              />
              <Tooltip content={<CustomTooltip />} />
              <Line 
                name="Vehicles Count"
                type="monotone" 
                dataKey="count" 
                stroke={COLORS.blue} 
                strokeWidth={3}
                dot={{ stroke: COLORS.blue, strokeWidth: 2, r: 4, fill: '#0f172a' }}
                activeDot={{ r: 6, strokeWidth: 0, fill: COLORS.indigo }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* 2. Movement Distribution Donut */}
      <div className="glass-panel p-6 flex flex-col h-[350px]">
        <h3 className="text-base font-bold text-white mb-4 tracking-wide uppercase">
          Movement Distribution
        </h3>
        <div className="flex-1 flex items-center justify-center relative min-h-0 text-xs">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={finalMovementPieData}
                cx="50%"
                cy="45%"
                innerRadius={60}
                outerRadius={80}
                paddingAngle={4}
                dataKey="value"
              >
                {finalMovementPieData.map((entry, index) => (
                  <Cell 
                    key={`cell-${index}`} 
                    fill={MOVEMENT_COLORS[index % MOVEMENT_COLORS.length]} 
                    stroke="rgba(15, 23, 42, 0.6)"
                    strokeWidth={2}
                  />
                ))}
              </Pie>
              <Tooltip content={<CustomPieTooltip />} />
              <Legend 
                layout="horizontal" 
                verticalAlign="bottom" 
                align="center"
                iconSize={8}
                iconType="circle"
                wrapperStyle={{ bottom: 0, fontSize: '11px', color: '#94a3b8' }}
              />
            </PieChart>
          </ResponsiveContainer>
          {movementPieData.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none pb-8">
              <span className="text-[11px] text-slate-500 font-medium tracking-wide">Awaiting Analysis...</span>
            </div>
          )}
        </div>
      </div>

      {/* 3. Vehicle Type Distribution Donut */}
      <div className="glass-panel p-6 flex flex-col h-[350px] lg:col-span-1">
        <h3 className="text-base font-bold text-white mb-4 tracking-wide uppercase">
          Vehicle Type Distribution
        </h3>
        <div className="flex-1 flex items-center justify-center relative min-h-0 text-xs">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={finalVehiclePieData}
                cx="50%"
                cy="45%"
                innerRadius={60}
                outerRadius={80}
                paddingAngle={4}
                dataKey="value"
              >
                {finalVehiclePieData.map((entry, index) => (
                  <Cell 
                    key={`cell-${index}`} 
                    fill={VEHICLE_COLORS[index % VEHICLE_COLORS.length]} 
                    stroke="rgba(15, 23, 42, 0.6)"
                    strokeWidth={2}
                  />
                ))}
              </Pie>
              <Tooltip content={<CustomPieTooltip />} />
              <Legend 
                layout="horizontal" 
                verticalAlign="bottom" 
                align="center"
                iconSize={8}
                iconType="circle"
                wrapperStyle={{ bottom: 0, fontSize: '10px', color: '#94a3b8' }}
              />
            </PieChart>
          </ResponsiveContainer>
          {vehiclePieData.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none pb-8">
              <span className="text-[11px] text-slate-500 font-medium tracking-wide">Awaiting Analysis...</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default VehicleChart;
