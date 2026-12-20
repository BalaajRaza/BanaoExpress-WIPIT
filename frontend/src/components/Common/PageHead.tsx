import React from 'react';

/**
 * Every workspace page opens the same way: the page's name set large and flush left, one line on what it is for,
 * and (optionally) the one figure that matters on the right.
 */
export const PageHead: React.FC<{
  title: React.ReactNode;
  meta?: React.ReactNode;
  /** The figure on the right: a big value and a short label under it. */
  figure?: { value: React.ReactNode; label: React.ReactNode; tone?: 'ink' | 'alert' | 'ok' | 'warn' };
  actions?: React.ReactNode;
}> = ({ title, meta, figure, actions }) => {
  const tone = figure?.tone === 'alert' ? 'text-alert' : figure?.tone === 'ok' ? 'text-stage-task-text'
    : figure?.tone === 'warn' ? 'text-amber-700' : 'text-ink';
  return (
    <header className="flex flex-wrap items-end gap-x-7 gap-y-3 pb-5">
      <h1 className="text-[44px] sm:text-[64px] font-black tracking-[-0.035em] leading-[0.9] text-ink">{title}</h1>
      {meta && <p className="text-[14px] leading-[1.45] text-slate-600 max-w-[460px]">{meta}</p>}
      {(figure || actions) && (
        <div className="ml-auto flex items-end gap-5">
          {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
          {figure && (
            <div className="text-right">
              <b className={`block text-[28px] font-black tracking-[-0.02em] leading-tight tnum ${tone}`}>{figure.value}</b>
              <span className="text-[13px] text-slate-600">{figure.label}</span>
            </div>
          )}
        </div>
      )}
    </header>
  );
};
