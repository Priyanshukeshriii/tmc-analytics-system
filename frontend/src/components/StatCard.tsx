import React from 'react';

interface StatCardProps {
  title: string;
  count: number;
  icon: React.ReactNode;
  colorClass?: string;
  subtitle?: string;
}

const StatCard: React.FC<StatCardProps> = ({
  title,
  count,
  icon,
  colorClass = 'text-primary',
  subtitle
}) => {
  return (
    <div className="glass-panel p-6 flex items-center justify-between transition-all duration-300 hover:scale-102 hover:border-slate-600/70 hover:shadow-[0_0_20px_rgba(56,189,248,0.15)] relative overflow-hidden group">
      {/* Decorative top border glow */}
      <div className={`absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r from-transparent via-current to-transparent opacity-50 group-hover:opacity-100 transition-opacity ${colorClass}`} />

      <div className="space-y-2">
        <span className="text-sm font-medium text-slate-400 tracking-wide uppercase">{title}</span>
        <div className="flex items-baseline gap-2">
          <span className="text-3xl font-extrabold text-white tracking-tight">
            {count.toLocaleString()}
          </span>
          {subtitle && (
            <span className="text-xs text-slate-400 font-normal">
              {subtitle}
            </span>
          )}
        </div>
      </div>

      <div className={`p-3 rounded-xl bg-slate-800/40 border border-slate-700/30 transition-all duration-300 group-hover:bg-slate-800/80 group-hover:border-slate-600/40 ${colorClass}`}>
        {icon}
      </div>
    </div>
  );
};

export default StatCard;
