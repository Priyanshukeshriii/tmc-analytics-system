import React from 'react';

interface StatCardProps {
  title: string;
  count: number;
  icon: React.ReactNode;
  colorClass?: string;
}

const StatCard: React.FC<StatCardProps> = ({ title, count, icon, colorClass = "text-primary" }) => {
  return (
    <div className="glass-panel p-6 flex items-center justify-between transition-transform hover:-translate-y-1 hover:shadow-2xl duration-300">
      <div>
        <h3 className="text-slate-400 font-medium text-sm uppercase tracking-wider mb-1">
          {title}
        </h3>
        <p className={`text-4xl font-bold ${colorClass}`}>
          {count.toLocaleString()}
        </p>
      </div>
      <div className={`p-4 rounded-full bg-slate-800/50 ${colorClass}`}>
        {icon}
      </div>
    </div>
  );
};

export default StatCard;
