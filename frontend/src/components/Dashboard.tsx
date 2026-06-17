import React, { useEffect, useState, useRef } from 'react';
import { ArrowUp, ArrowRight, ArrowLeft, Activity } from 'lucide-react';
import StatCard from './StatCard';
import VehicleChart from './VehicleChart';
import LiveStream from './LiveStream';

interface MovementCounts {
  straight: number;
  left: number;
  right: number;
}

interface VehicleData {
  two_wheeler: number;
  car_class: number;
  truck_class: number;
}

const Dashboard: React.FC = () => {
  const [counts, setCounts] = useState<MovementCounts>({ straight: 0, left: 0, right: 0 });
  const [vehicles, setVehicles] = useState<VehicleData>({ two_wheeler: 0, car_class: 0, truck_class: 0 });
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  // Fetch initial data
  useEffect(() => {
    const fetchInitialData = async () => {
      try {
        const [countsRes, vehiclesRes] = await Promise.all([
          fetch('/api/v1/live-counts'),
          fetch('/api/v1/vehicles')
        ]);
        
        if (countsRes.ok) {
          const countsData = await countsRes.json();
          // Aggregate total counts per movement
          const newCounts = { straight: 0, left: 0, right: 0 };
          
          Object.entries(countsData).forEach(([movement, categories]: [string, any]) => {
            if (movement in newCounts) {
              const total = Object.values(categories).reduce((acc: any, val: any) => acc + val, 0) as number;
              newCounts[movement as keyof MovementCounts] = total;
            }
          });
          setCounts(newCounts);
        }
        
        if (vehiclesRes.ok) {
          const vehiclesData = await vehiclesRes.json();
          setVehicles({
            two_wheeler: vehiclesData.two_wheeler || 0,
            car_class: vehiclesData.car_class || 0,
            truck_class: vehiclesData.truck_class || 0,
          });
        }
      } catch (error) {
        console.error("Failed to fetch initial dashboard data:", error);
      }
    };

    fetchInitialData();
  }, []);

  // WebSocket Integration for real-time updates
  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host; // assumes proxy is setup, or use localhost:8000
    // For local dev where backend is 8000, we hardcode if needed, but Vite proxy is best.
    const wsUrl = `${protocol}//localhost:8000/api/v1/ws/live`;
    
    const connectWs = () => {
      const ws = new WebSocket(wsUrl);
      
      ws.onopen = () => setIsConnected(true);
      ws.onclose = () => {
        setIsConnected(false);
        // Reconnect logic
        setTimeout(connectWs, 3000);
      };
      
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          // Expected payload from backend when a vehicle is counted:
          // { type: 'NEW_EVENT', data: { movement: 'left', vehicle_group: 'Car Class' } }
          if (data.type === 'NEW_EVENT' && data.data) {
            const { movement, vehicle_group } = data.data;
            const movKey = movement.toLowerCase() as keyof MovementCounts;
            const vehKey = vehicle_group.toLowerCase().replace(' ', '_') as keyof VehicleData;
            
            setCounts(prev => ({
              ...prev,
              [movKey]: (prev[movKey] || 0) + 1
            }));
            
            setVehicles(prev => ({
              ...prev,
              [vehKey]: (prev[vehKey] || 0) + 1
            }));
          }
        } catch (e) {
          // Ignore non-JSON messages like 'pong'
        }
      };
      
      wsRef.current = ws;
    };

    connectWs();
    
    // Ping interval to keep connection alive
    const pingInterval = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send('ping');
      }
    }, 15000);

    return () => {
      clearInterval(pingInterval);
      wsRef.current?.close();
    };
  }, []);

  return (
    <div className="container mx-auto px-4 py-8 max-w-7xl">
      <header className="mb-8 flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold bg-gradient-to-r from-primary to-accent bg-clip-text text-transparent">
            TMC Dashboard
          </h1>
          <p className="text-slate-400 mt-1">Real-time Turning Movement Counts</p>
        </div>
        
        <div className="flex items-center gap-2 px-4 py-2 glass-panel !rounded-full">
          <Activity className={`w-5 h-5 ${isConnected ? 'text-green-400' : 'text-red-400'}`} />
          <span className="text-sm font-medium text-slate-300">
            {isConnected ? 'System Online' : 'Connecting...'}
          </span>
        </div>
      </header>

      {/* Movement Stats Row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
        <StatCard 
          title="Left Turn" 
          count={counts.left} 
          icon={<ArrowLeft className="w-8 h-8" />}
          colorClass="text-accent"
        />
        <StatCard 
          title="Straight" 
          count={counts.straight} 
          icon={<ArrowUp className="w-8 h-8" />}
          colorClass="text-primary"
        />
        <StatCard 
          title="Right Turn" 
          count={counts.right} 
          icon={<ArrowRight className="w-8 h-8" />}
          colorClass="text-secondary"
        />
      </div>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Live Video Feed (Takes up 2/3 width on large screens) */}
        <div className="lg:col-span-2">
          <LiveStream isLive={isConnected} />
        </div>
        
        {/* Vehicle Classification Breakdown */}
        <div className="lg:col-span-1">
          <VehicleChart data={vehicles} />
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
