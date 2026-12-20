import React, { useRef, useState } from 'react';
import { ArrowRight, Check, ChevronDown, Minus } from 'lucide-react';
import { PlanId } from '../../services/plan';
import { ColorField, Glass, useBlushes } from './primitives';

/** Contact address for the Enterprise tier. Change it here; it is used nowhere else. */
export const ENTERPRISE_CONTACT = 'mailto:sales@wipit.dev?subject=WIPit%20Enterprise';

type Billing = 'monthly' | 'annual';
const ANNUAL_DISCOUNT = 0.2;

interface Tier {
  id: PlanId;
  name: string;
  usd: number | null; // per seat per month; null = custom
  pkr: number | null;
  scope: string;
  features: string[];
  autonomy: string;
  cta: string;
  featured?: boolean;
}

const TIERS: Tier[] = [
  {
    id: 'free', name: 'Free', usd: 0, pkr: 0,
    scope: '1 active project, up to 3 team members',
    features: ['Live automated Kanban board', '1 source of truth', 'Project Analysis Dashboard'],
    autonomy: 'Shadow Mode only',
    cta: 'Start Free',
  },
  {
    id: 'team', name: 'Team (Pro)', usd: 12, pkr: 3360, featured: true,
    scope: 'Up to 5 active projects, up to 20 team members',
    features: ['Unlimited sources of truth', 'Final documentation and live doc builder', 'Code Intelligence'],
    autonomy: 'Shadow and Semi-Autonomous (85%+)',
    cta: 'Start 14-Day Trial',
  },
  {
    id: 'business', name: 'Business', usd: 25, pkr: 7000,
    scope: 'Unlimited projects and team members',
    features: ['Automated sprint summaries', 'Custom document generation', 'Cross-repo dependency graphs', 'Priority SLA alerts'],
    autonomy: 'All three modes',
    cta: 'Upgrade to Business',
  },
  {
    id: 'enterprise', name: 'Enterprise', usd: null, pkr: null,
    scope: 'Unlimited everything',
    features: ['VPC or on-premise runtime', 'Bring your own LLM keys', 'SSO / SAML and dedicated support', 'Zero-retention guarantee'],
    autonomy: 'All modes plus custom policies',
    cta: 'Contact Enterprise Sales',
  },
];

type Cell = boolean | string;
const COMPARE: { label: string; cells: [Cell, Cell, Cell, Cell] }[] = [
  { label: 'Active projects', cells: ['1', '5', 'Unlimited', 'Unlimited'] },
  { label: 'Team members', cells: ['3', '20', 'Unlimited', 'Unlimited'] },
  { label: 'Sources of truth', cells: ['1', 'Unlimited', 'Unlimited', 'Unlimited'] },
  { label: 'Live automated Kanban board', cells: [true, true, true, true] },
  { label: 'Project Analysis Dashboard', cells: [true, true, true, true] },
  { label: 'Shadow Mode', cells: [true, true, true, true] },
  { label: 'Semi-Autonomous Mode (85%+)', cells: [false, true, true, true] },
  { label: 'Fully Autonomous Mode', cells: [false, false, true, true] },
  { label: 'Code Intelligence', cells: [false, true, true, true] },
  { label: 'Final documentation and live doc builder', cells: [false, true, true, true] },
  { label: 'Automated sprint summaries', cells: [false, false, true, true] },
  { label: 'Custom document generation', cells: [false, false, true, true] },
  { label: 'Cross-repo dependency graphs', cells: [false, false, true, true] },
  { label: 'Priority SLA alerts', cells: [false, false, true, true] },
  { label: 'Self-hosted runtime (VPC or on-premise)', cells: [false, false, false, true] },
  { label: 'Bring your own LLM keys (Ollama, OpenAI, Anthropic)', cells: [false, false, false, true] },
  { label: 'SSO / SAML', cells: [false, false, false, true] },
  { label: 'Zero-retention guarantee', cells: [false, false, false, true] },
  { label: 'Custom policy engines', cells: [false, false, false, true] },
  { label: 'Dedicated support', cells: [false, false, false, true] },
];

const usd = (n: number) => (Number.isInteger(n) ? `$${n}` : `$${n.toFixed(2)}`);
const pkr = (n: number) => `PKR ${Math.round(n).toLocaleString('en-US')}`;

export const PricingSection: React.FC<{ onChoose: (plan: PlanId) => void }> = ({ onChoose }) => {
  const [billing, setBilling] = useState<Billing>('monthly');
  const [compareOpen, setCompareOpen] = useState(false);
  const sectionRef = useRef<HTMLElement>(null);
  useBlushes(sectionRef);
  const factor = billing === 'annual' ? 1 - ANNUAL_DISCOUNT : 1;

  return (
    <section ref={sectionRef} id="pricing" data-theme="dark" aria-labelledby="pricing-title" className="relative overflow-hidden bg-[#06080F] py-28 text-white sm:py-40">
      <ColorField className="left-[18%] top-[22%] h-[460px] w-[460px] opacity-50" color="#7C3AED" depth={60} />
      <ColorField className="right-[8%] bottom-[18%] h-96 w-96 opacity-35" color="#06B6D4" depth={-45} />

      <div className="relative mx-auto max-w-6xl px-5">
        <div className="flex flex-col gap-8 lg:flex-row lg:items-end lg:justify-between">
          <h2 id="pricing-title" className="max-w-2xl font-brico text-[clamp(36px,5vw,64px)] font-semibold leading-[0.98] tracking-[-0.03em]">
            Priced per seat. Autonomy unlocks as you grow.
          </h2>
          <div className="flex items-center gap-1 self-start rounded-xl border border-white/10 bg-white/[0.05] p-1 backdrop-blur-xl lg:self-auto" role="group" aria-label="Billing period">
            {(['monthly', 'annual'] as const).map((b) => (
              <button key={b} type="button" aria-pressed={billing === b} onClick={() => setBilling(b)} className={`h-9 rounded-lg px-4 font-dm text-[14px] font-medium ${billing === b ? 'bg-white text-[#06080F]' : 'text-white/60 hover:text-white'}`}>
                {b === 'monthly' ? 'Monthly' : 'Annual, save 20%'}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-16 grid gap-5 md:grid-cols-2 xl:grid-cols-4 xl:items-start">
          {TIERS.map((t) => {
            const price = t.usd === null ? null : t.usd * factor;
            return (
              <Glass
                as="article"
                tone="dark"
                key={t.id}
                className={`flex flex-col p-6 ${t.featured ? 'border-violet-400/50 bg-violet-500/[0.12] xl:-mt-8 xl:pb-10 shadow-[0_1px_0_rgba(255,255,255,0.12)_inset,0_40px_100px_-40px_rgba(124,58,237,0.9)]' : ''}`}
              >
                <h3 className="flex items-center justify-between font-dm text-[15px] font-semibold">
                  {t.name}
                  {t.featured && <span className="font-dm text-[12px] font-medium text-violet-300">Most popular</span>}
                </h3>
                <div className="mt-6">
                  {price === null ? (
                    <p className="font-brico text-[44px] font-semibold leading-none tracking-[-0.03em]">Custom</p>
                  ) : (
                    <p className="flex items-baseline gap-2">
                      <span className="font-jet text-[44px] font-medium leading-none tracking-[-0.04em]">{usd(price)}</span>
                      <span className="font-dm text-[13px] text-white/50">{t.usd ? 'seat / month' : 'month'}</span>
                    </p>
                  )}
                  <p className="mt-2 h-4 font-jet text-[11.5px] text-white/40">
                    {price === null ? 'Annual contract' : `${pkr((t.pkr ?? 0) * factor)}${billing === 'annual' && t.usd ? ', billed yearly' : ''}`}
                  </p>
                </div>
                <p className="mt-5 font-dm text-[14px] text-white/80">{t.scope}</p>
                <p className="mt-1 font-dm text-[13px] text-violet-300">{t.autonomy}</p>
                <ul className="mt-6 space-y-2.5 font-dm text-[13.5px] text-white/70">
                  {t.features.map((f) => (
                    <li key={f} className="flex gap-2.5"><Check className="mt-0.5 size-3.5 shrink-0 text-emerald-400" />{f}</li>
                  ))}
                </ul>
                {t.id === 'enterprise' ? (
                  <a href={ENTERPRISE_CONTACT} className="mt-8 inline-flex h-11 items-center justify-center gap-2 rounded-lg border border-white/15 font-dm text-[14px] font-semibold hover:bg-white/[0.07]">
                    {t.cta}<ArrowRight className="size-4" />
                  </a>
                ) : (
                  <button type="button" onClick={() => onChoose(t.id)} className={`mt-8 inline-flex h-11 items-center justify-center gap-2 rounded-lg font-dm text-[14px] font-semibold ${t.featured ? 'bg-violet-600 shadow-[0_1px_0_rgba(255,255,255,0.25)_inset] hover:bg-violet-500' : 'border border-white/15 hover:bg-white/[0.07]'}`}>
                    {t.cta}<ArrowRight className="size-4" />
                  </button>
                )}
              </Glass>
            );
          })}
        </div>

        <Glass tone="dark" className="mt-10">
          <button type="button" onClick={() => setCompareOpen((v) => !v)} aria-expanded={compareOpen} aria-controls="compare-table" className="flex w-full items-center justify-between px-6 py-5 text-left font-dm text-[15px] font-semibold">
            Compare all features
            <ChevronDown className={`size-4 text-white/50 transition-transform ${compareOpen ? 'rotate-180' : ''}`} />
          </button>
          {compareOpen && (
            <div id="compare-table" className="overflow-x-auto border-t border-white/10">
              <table className="w-full min-w-[640px] font-dm text-[13.5px]">
                <thead>
                  <tr className="text-left text-[12.5px] text-white/45">
                    <th scope="col" className="px-6 py-3 font-medium">Feature</th>
                    {TIERS.map((t) => <th key={t.id} scope="col" className={`px-4 py-3 text-center font-medium ${t.featured ? 'text-violet-300' : ''}`}>{t.name}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {COMPARE.map((row) => (
                    <tr key={row.label} className="border-t border-white/[0.06]">
                      <th scope="row" className="px-6 py-3 text-left font-normal text-white/75">{row.label}</th>
                      {row.cells.map((c, i) => (
                        <td key={i} className="px-4 py-3 text-center">
                          {typeof c === 'string' ? <span className="font-jet text-[12px] text-white/75">{c}</span>
                            : c ? <Check className="mx-auto size-4 text-emerald-400" aria-label="Included" />
                            : <Minus className="mx-auto size-4 text-white/15" aria-label="Not included" />}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Glass>
      </div>
    </section>
  );
};
