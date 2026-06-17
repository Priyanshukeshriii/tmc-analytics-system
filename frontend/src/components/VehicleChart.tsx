import React from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js';
import { Bar } from 'react-chartjs-2';

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
);

interface VehicleChartProps {
  data: {
    two_wheeler: number;
    car_class: number;
    truck_class: number;
  };
}

const VehicleChart: React.FC<VehicleChartProps> = ({ data }) => {
  const chartData = {
    labels: ['Two Wheeler', 'Car Class', 'Truck Class'],
    datasets: [
      {
        label: 'Vehicles Detected',
        data: [data.two_wheeler || 0, data.car_class || 0, data.truck_class || 0],
        backgroundColor: [
          'rgba(56, 189, 248, 0.8)',  // primary / sky-400
          'rgba(129, 140, 248, 0.8)', // secondary / indigo-400
          'rgba(244, 114, 182, 0.8)', // accent / pink-400
        ],
        borderColor: [
          'rgba(56, 189, 248, 1)',
          'rgba(129, 140, 248, 1)',
          'rgba(244, 114, 182, 1)',
        ],
        borderWidth: 1,
        borderRadius: 4,
      },
    ],
  };

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        display: false,
      },
      title: {
        display: false,
      },
    },
    scales: {
      y: {
        beginAtZero: true,
        grid: {
          color: 'rgba(255, 255, 255, 0.1)',
        },
        ticks: {
          color: '#cbd5e1', // slate-300
        }
      },
      x: {
        grid: {
          display: false,
        },
        ticks: {
          color: '#cbd5e1', // slate-300
        }
      }
    },
  };

  return (
    <div className="glass-panel p-6 h-[300px] flex flex-col">
      <h3 className="text-slate-200 font-semibold text-lg mb-4">Vehicle Class Breakdown</h3>
      <div className="flex-1 relative">
        <Bar data={chartData} options={options} />
      </div>
    </div>
  );
};

export default VehicleChart;
