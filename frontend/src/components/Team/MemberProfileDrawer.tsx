import React, { useState, useEffect } from 'react';
import { 
  X, 
  Plus, 
  Trash2, 
  GitCommit, 
  Award, 
  Briefcase, 
  Tag, 
  Save, 
  Loader2
} from 'lucide-react';
import { User, UserRole } from '../../types';
import { api } from '../../services/api';

interface MemberProfileDrawerProps {
  user: User | null;
  onClose: () => void;
  onProfileUpdated: () => void;
}

interface SkillItem {
  id: string;
  name: string;
  category: string;
  proficiency: number;
  source: string;
  confirmed: boolean;
}

export const MemberProfileDrawer: React.FC<MemberProfileDrawerProps> = ({
  user,
  onClose,
  onProfileUpdated
}) => {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  // Profile Form State
  const [name, setName] = useState('');
  const [role, setRole] = useState<UserRole>('FULLSTACK');
  const [title, setTitle] = useState('');
  const [seniority, setSeniority] = useState('MID');
  const [yearsExperience, setYearsExperience] = useState<number | ''>('');
  const [timezone, setTimezone] = useState('');
  const [notes, setNotes] = useState('');

  // Collections
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [domains, setDomains] = useState<string[]>([]);
  const [identities, setIdentities] = useState<string[]>([]);

  // Add skill form state
  const [newSkillName, setNewSkillName] = useState('');
  const [newSkillCategory, setNewSkillCategory] = useState('LANGUAGE');
  const [newSkillProficiency, setNewSkillProficiency] = useState(2);
  const [showAddSkill, setShowAddSkill] = useState(false);

  // Add domain form state
  const [newDomain, setNewDomain] = useState('');

  // Add alias form state
  const [newAlias, setNewAlias] = useState('');

  // Fetch full profile on open
  useEffect(() => {
    if (!user) return;
    setLoading(true);

    api.getUserProfile(user.id)
      .then((p) => {
        setName(p.name || user.name);
        setRole((p.role || user.role) as UserRole);
        setTitle(p.title || '');
        setSeniority(p.seniority || 'MID');
        setYearsExperience(p.years_experience ?? '');
        setTimezone(p.timezone || '');
        setNotes(p.notes || '');
        setSkills(p.skills || []);
        setDomains(p.domains || []);
        setIdentities(p.identities || user.git_usernames || []);
      })
      .catch((err) => {
        console.warn('Could not fetch user profile:', err);
        setName(user.name);
        setRole(user.role);
        setIdentities(user.git_usernames || []);
      })
      .finally(() => setLoading(false));
  }, [user]);

  if (!user) return null;

  const handleSaveProfile = async () => {
    setSaving(true);
    try {
      await api.updateUserProfile(user.id, {
        name: name.trim(),
        role,
        title: title.trim() || undefined,
        seniority,
        years_experience: yearsExperience === '' ? undefined : Number(yearsExperience),
        timezone: timezone.trim() || undefined,
        notes: notes.trim() || undefined
      });
      onProfileUpdated();
    } catch (err: any) {
      alert(`Failed to save profile: ${err.message || err}`);
    } finally {
      setSaving(false);
    }
  };

  const handleAddSkill = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newSkillName.trim()) return;

    try {
      const added = await api.addUserSkill(user.id, {
        name: newSkillName.trim(),
        category: newSkillCategory,
        proficiency: newSkillProficiency,
        source: 'MANUAL',
        confirmed: true
      });
      setSkills(prev => [...prev.filter(s => s.id !== added.id), added]);
      setNewSkillName('');
      setShowAddSkill(false);
      onProfileUpdated();
    } catch (err: any) {
      alert(`Could not add skill: ${err.message || err}`);
    }
  };

  const handleConfirmSkill = async (skillId: string) => {
    try {
      await api.confirmUserSkill(user.id, skillId);
      setSkills(prev => prev.map(s => s.id === skillId ? { ...s, confirmed: true } : s));
      onProfileUpdated();
    } catch (err: any) {
      alert(`Could not confirm skill: ${err.message || err}`);
    }
  };

  const handleDeleteSkill = async (skillId: string) => {
    try {
      await api.deleteUserSkill(user.id, skillId);
      setSkills(prev => prev.filter(s => s.id !== skillId));
      onProfileUpdated();
    } catch (err: any) {
      alert(`Could not delete skill: ${err.message || err}`);
    }
  };

  const handleAddDomain = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newDomain.trim()) return;

    try {
      await api.addUserDomain(user.id, newDomain.trim());
      setDomains(prev => [...prev, newDomain.trim()]);
      setNewDomain('');
      onProfileUpdated();
    } catch (err: any) {
      alert(`Could not add domain: ${err.message || err}`);
    }
  };

  const handleDeleteDomain = async (domain: string) => {
    try {
      await api.deleteUserDomain(user.id, domain);
      setDomains(prev => prev.filter(d => d !== domain));
      onProfileUpdated();
    } catch (err: any) {
      alert(`Could not delete domain: ${err.message || err}`);
    }
  };

  const handleAddAlias = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newAlias.trim()) return;

    try {
      await api.addUserIdentity(user.id, {
        identity: newAlias.trim(),
        identity_type: 'USERNAME'
      });
      setIdentities(prev => [...prev, newAlias.trim()]);
      setNewAlias('');
      onProfileUpdated();
    } catch (err: any) {
      alert(`Could not add alias: ${err.message || err}`);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 animate-in fade-in duration-150">
      <div className="w-full max-w-xl bg-white h-full shadow-2xl flex flex-col border-l border-slate-200 overflow-hidden">
        
        {/* Header */}
        <div className="p-5 border-b border-slate-100 flex items-center justify-between bg-slate-50/70 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-purple-600 text-white font-semibold flex items-center justify-center text-sm shadow-2xs">
              {user.name.slice(0, 2).toUpperCase()}
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900">{name || user.name}</h2>
              <p className="text-xs text-slate-400 font-mono">{user.email}</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleSaveProfile}
              disabled={saving}
              className="px-3.5 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold shadow-2xs flex items-center gap-1.5 transition-colors disabled:opacity-50"
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
              <span>Save</span>
            </button>
            <button
              onClick={onClose}
              className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-100 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Content Area */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {loading ? (
            <div className="py-20 text-center space-y-2">
              <Loader2 className="w-8 h-8 text-purple-600 animate-spin mx-auto" />
              <p className="text-xs text-slate-400">Loading developer profile & expertise data...</p>
            </div>
          ) : (
            <>
              {/* Basic & Seniority Details */}
              <div className="space-y-4 bg-slate-50/50 p-4 rounded-2xl border border-slate-200/80">
                <span className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                  <Briefcase className="w-4 h-4 text-purple-600" />
                  Engineering Role & Seniority
                </span>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Full Name
                    </label>
                    <input
                      type="text"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white font-medium"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Project Role
                    </label>
                    <select
                      value={role}
                      onChange={(e) => setRole(e.target.value as UserRole)}
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white font-medium"
                    >
                      <option value="FULLSTACK">FULLSTACK</option>
                      <option value="BACKEND">BACKEND</option>
                      <option value="FRONTEND">FRONTEND</option>
                      <option value="DEVOPS">DEVOPS</option>
                      <option value="PM">PM</option>
                      <option value="QA">QA</option>
                      <option value="DESIGN">DESIGN</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Professional Title
                    </label>
                    <input
                      type="text"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="e.g. Senior Backend Engineer"
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Seniority Level
                    </label>
                    <select
                      value={seniority}
                      onChange={(e) => setSeniority(e.target.value)}
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white font-medium"
                    >
                      <option value="LEAD">LEAD (Staff / Principal)</option>
                      <option value="SENIOR">SENIOR</option>
                      <option value="MID">MID LEVEL</option>
                      <option value="JUNIOR">JUNIOR / ASSOCIATE</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Years of Experience
                    </label>
                    <input
                      type="number"
                      value={yearsExperience}
                      onChange={(e) => setYearsExperience(e.target.value === '' ? '' : parseInt(e.target.value))}
                      placeholder="e.g. 5"
                      min={0}
                      max={40}
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Timezone
                    </label>
                    <input
                      type="text"
                      value={timezone}
                      onChange={(e) => setTimezone(e.target.value)}
                      placeholder="e.g. UTC+1, EST, PST"
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                    />
                  </div>

                  <div className="col-span-2">
                    <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                      Notes / Architectural Background
                    </label>
                    <textarea
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      rows={2}
                      placeholder="Strengths in distributed databases, microservice event streams..."
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 text-xs bg-white resize-none"
                    />
                  </div>
                </div>
              </div>

              {/* Skills & AI Inferred Expertise */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                    <Award className="w-4 h-4 text-purple-600" />
                    Skills & Verified Proficiencies ({skills.length})
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowAddSkill(!showAddSkill)}
                    className="text-xs font-semibold text-purple-600 hover:text-purple-700 flex items-center gap-1"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Skill</span>
                  </button>
                </div>

                {/* Add Skill Form */}
                {showAddSkill && (
                  <form onSubmit={handleAddSkill} className="p-3 bg-purple-50/50 border border-purple-200 rounded-xl space-y-2">
                    <div className="grid grid-cols-12 gap-2">
                      <input
                        type="text"
                        value={newSkillName}
                        onChange={(e) => setNewSkillName(e.target.value)}
                        placeholder="Skill (e.g. Python, React, PostgreSQL)"
                        className="col-span-6 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                        autoFocus
                      />
                      <select
                        value={newSkillCategory}
                        onChange={(e) => setNewSkillCategory(e.target.value)}
                        className="col-span-3 px-2 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                      >
                        <option value="LANGUAGE">Language</option>
                        <option value="FRAMEWORK">Framework</option>
                        <option value="DATABASE">Database</option>
                        <option value="DEVOPS">DevOps</option>
                        <option value="DOMAIN">Domain</option>
                      </select>
                      <select
                        value={newSkillProficiency}
                        onChange={(e) => setNewSkillProficiency(Number(e.target.value))}
                        className="col-span-3 px-2 py-1.5 rounded-lg border border-slate-200 text-xs bg-white"
                      >
                        <option value={1}>1: Beginner</option>
                        <option value={2}>2: Competent</option>
                        <option value={3}>3: Proficient</option>
                        <option value={4}>4: Expert</option>
                      </select>
                    </div>
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setShowAddSkill(false)}
                        className="px-2.5 py-1 text-xs text-slate-500 hover:bg-slate-100 rounded-md"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        className="px-3 py-1 text-xs font-semibold bg-purple-600 text-white rounded-md shadow-2xs"
                      >
                        Save Skill
                      </button>
                    </div>
                  </form>
                )}

                {/* Skills List */}
                {skills.length > 0 ? (
                  <div className="space-y-1.5">
                    {skills.map((skill) => (
                      <div
                        key={skill.id}
                        className={`p-2.5 rounded-xl border flex items-center justify-between transition-colors ${
                          !skill.confirmed
                            ? 'bg-amber-50/60 border-amber-200'
                            : 'bg-white border-slate-200 shadow-2xs'
                        }`}
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-xs text-slate-900">{skill.name}</span>
                          <span className="text-[11px] font-mono text-slate-400 bg-slate-100 px-1.5 py-0.5 rounded">
                            {skill.category}
                          </span>
                          <div className="flex items-center gap-0.5 ml-1">
                            {[1, 2, 3, 4].map((star) => (
                              <span
                                key={star}
                                className={`w-1.5 h-1.5 rounded-full ${
                                  star <= skill.proficiency ? 'bg-purple-600' : 'bg-slate-200'
                                }`}
                              />
                            ))}
                          </div>
                          {!skill.confirmed && (
                            <span className="text-[11px] font-medium bg-amber-100 text-amber-800 px-1.5 py-0.5 rounded">
                              Git Inferred
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          {!skill.confirmed && (
                            <button
                              type="button"
                              onClick={() => handleConfirmSkill(skill.id)}
                              className="px-2 py-0.5 rounded-md bg-purple-600 hover:bg-purple-700 text-white text-[11px] font-semibold transition-colors"
                            >
                              Confirm
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleDeleteSkill(skill.id)}
                            className="p-1 text-slate-300 hover:text-red-500 rounded"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-400 italic">No skills recorded yet.</p>
                )}
              </div>

              {/* Past Domains */}
              <div className="space-y-2">
                <span className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                  <Tag className="w-4 h-4 text-purple-600" />
                  Past Architectural Domains
                </span>

                <div className="flex flex-wrap items-center gap-1.5">
                  {domains.map((dom) => (
                    <span
                      key={dom}
                      className="px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 text-xs font-medium flex items-center gap-1.5"
                    >
                      <span>{dom}</span>
                      <button
                        type="button"
                        onClick={() => handleDeleteDomain(dom)}
                        className="text-slate-400 hover:text-red-500"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}

                  <form onSubmit={handleAddDomain} className="inline-flex">
                    <input
                      type="text"
                      value={newDomain}
                      onChange={(e) => setNewDomain(e.target.value)}
                      placeholder="+ Add Domain"
                      className="px-2.5 py-1 text-xs rounded-lg border border-dashed border-slate-300 bg-white placeholder:text-slate-400 focus:outline-none w-28"
                    />
                  </form>
                </div>
              </div>

              {/* Git Identities */}
              <div className="space-y-2">
                <span className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                  <GitCommit className="w-4 h-4 text-purple-600" />
                  Recognized Git Committer Aliases
                </span>

                <div className="flex flex-wrap items-center gap-1.5">
                  {identities.map((alias) => (
                    <span
                      key={alias}
                      className="px-2.5 py-1 rounded-lg bg-purple-50 text-purple-700 font-mono text-xs font-semibold border border-purple-200"
                    >
                      @{alias}
                    </span>
                  ))}

                  <form onSubmit={handleAddAlias} className="inline-flex">
                    <input
                      type="text"
                      value={newAlias}
                      onChange={(e) => setNewAlias(e.target.value)}
                      placeholder="+ Add Alias"
                      className="px-2.5 py-1 text-xs rounded-lg border border-dashed border-slate-300 bg-white font-mono placeholder:text-slate-400 focus:outline-none w-28"
                    />
                  </form>
                </div>
              </div>
            </>
          )}
        </div>

      </div>
    </div>
  );
};
