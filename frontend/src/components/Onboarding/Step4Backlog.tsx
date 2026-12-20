import React, { useState, useRef } from 'react';
import { 
  Layers, 
  UploadCloud, 
  FileText, 
  Sparkles, 
  Plus, 
  Trash2, 
  Loader2, 
  AlertCircle, 
  ChevronDown, 
  ChevronUp, 
  Check, 
  ListTodo
} from 'lucide-react';
import { OnboardingTaskItem, OnboardingRosterMember, TaskPriority, ProjectArchetype } from '../../types';
import { api } from '../../services/api';

interface Step4BacklogProps {
  tasks: OnboardingTaskItem[];
  roster: OnboardingRosterMember[];
  archetype: ProjectArchetype;
  onChange: (tasks: OnboardingTaskItem[]) => void;
  error?: string | null;
}

type BacklogMode = 'UPLOAD' | 'PASTE' | 'PROMPT' | 'MANUAL';

export const Step4Backlog: React.FC<Step4BacklogProps> = ({
  tasks,
  roster,
  archetype,
  onChange,
  error
}) => {
  const [mode, setMode] = useState<BacklogMode>(tasks.length > 0 ? 'MANUAL' : 'UPLOAD');
  const [isParsing, setIsParsing] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);

  // Input states
  const [specText, setSpecText] = useState('');
  const [intentPrompt, setIntentPrompt] = useState('');
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  // Helper to run standalone PRD parse
  const runParse = async (formData: FormData) => {
    setIsParsing(true);
    setParseError(null);
    try {
      formData.append('archetype', archetype);
      if (roster.length > 0) {
        formData.append('candidate_roster', JSON.stringify(roster));
      }

      const res = await api.parseStandalonePRD(formData);
      if (res && res.tasks) {
        const converted: OnboardingTaskItem[] = res.tasks.map(t => ({
          title: t.title,
          description: t.description || undefined,
          priority: t.priority || 'MEDIUM',
          target_role: t.target_role || 'FULLSTACK',
          assigned_to_email: t.assigned_to || undefined,
          assignment_receipt: t.assignment_receipt || undefined,
          acceptance_criteria: t.acceptance_criteria || []
        }));
        onChange(converted);
        setMode('MANUAL'); // Switch to review grid
      }
    } catch (err: any) {
      setParseError(err.message || 'Could not turn the requirements into tasks.');
    } finally {
      setIsParsing(false);
    }
  };

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const fd = new FormData();
    fd.append('file', file);
    fd.append('document_title', file.name.split('.')[0]);
    runParse(fd);
  };

  const handleParseText = () => {
    if (!specText.trim()) return;
    const fd = new FormData();
    fd.append('raw_text', specText.trim());
    fd.append('document_title', 'Pasted Requirements');
    runParse(fd);
  };

  const handleParsePrompt = () => {
    if (!intentPrompt.trim()) return;
    const fd = new FormData();
    fd.append('intent', intentPrompt.trim());
    fd.append('document_title', 'AI Scaffolded Backlog');
    runParse(fd);
  };

  // Add a blank task manually
  const handleAddNewTask = () => {
    const newTask: OnboardingTaskItem = {
      title: 'New Feature Task',
      description: '',
      priority: 'MEDIUM',
      target_role: 'FULLSTACK',
      assigned_to_email: roster.length > 0 ? roster[0].email : undefined,
      acceptance_criteria: ['Acceptance criteria 1']
    };
    onChange([...tasks, newTask]);
    setExpandedIndex(tasks.length);
  };

  // Update existing task
  const handleUpdateTask = (index: number, updates: Partial<OnboardingTaskItem>) => {
    onChange(
      tasks.map((t, idx) => (idx === index ? { ...t, ...updates } : t))
    );
  };

  // Delete task
  const handleDeleteTask = (index: number) => {
    onChange(tasks.filter((_, idx) => idx !== index));
    if (expandedIndex === index) setExpandedIndex(null);
  };

  // Add acceptance criteria to task
  const handleAddCriteria = (taskIndex: number) => {
    const target = tasks[taskIndex];
    handleUpdateTask(taskIndex, {
      acceptance_criteria: [...target.acceptance_criteria, 'New acceptance criteria']
    });
  };

  // Remove acceptance criteria from task
  const handleRemoveCriteria = (taskIndex: number, critIndex: number) => {
    const target = tasks[taskIndex];
    handleUpdateTask(taskIndex, {
      acceptance_criteria: target.acceptance_criteria.filter((_, idx) => idx !== critIndex)
    });
  };

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      <div>
        <h2 className="text-xl font-semibold text-slate-900 tracking-tight flex items-center gap-2">
          <Layers className="w-5 h-5 text-purple-600" />
          Backlog and requirements
        </h2>
        <p className="text-sm text-slate-500 mt-1">
          Deconstruct a PRD document, specification text, or AI intent prompt into structured Kanban tasks automatically assigned to your roster.
        </p>
      </div>

      {(error || parseError) && (
        <div className="p-3.5 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
          <span>{error || parseError}</span>
        </div>
      )}

      {/* Mode Selector Tabs */}
      <div className="grid grid-cols-4 gap-2 p-1 bg-slate-100 rounded-xl">
        <button
          type="button"
          onClick={() => setMode('UPLOAD')}
          className={`py-2 px-2.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
            mode === 'UPLOAD'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <UploadCloud className="w-3.5 h-3.5" />
          Upload PRD
        </button>

        <button
          type="button"
          onClick={() => setMode('PASTE')}
          className={`py-2 px-2.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
            mode === 'PASTE'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <FileText className="w-3.5 h-3.5" />
          Paste Spec
        </button>

        <button
          type="button"
          onClick={() => setMode('PROMPT')}
          className={`py-2 px-2.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
            mode === 'PROMPT'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          AI Prompt
        </button>

        <button
          type="button"
          onClick={() => setMode('MANUAL')}
          className={`py-2 px-2.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all ${
            mode === 'MANUAL'
              ? 'bg-white text-purple-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <ListTodo className="w-3.5 h-3.5" />
          Review Tasks ({tasks.length})
        </button>
      </div>

      {/* Upload Mode */}
      {mode === 'UPLOAD' && (
        <div className="space-y-4">
          <div
            onClick={() => fileInputRef.current?.click()}
            className="p-8 border-2 border-dashed border-purple-200 hover:border-purple-400 bg-purple-50/20 hover:bg-purple-50/40 rounded-2xl cursor-pointer text-center space-y-3 transition-colors"
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.md,.txt,.markdown"
              onChange={handleFileUpload}
              className="hidden"
            />
            {isParsing ? (
              <div className="py-4 space-y-3">
                <Loader2 className="w-8 h-8 text-purple-600 animate-spin mx-auto" />
                <p className="text-xs font-semibold text-purple-900">
                  Turning your PRD into tasks and assigning them...
                </p>
              </div>
            ) : (
              <>
                <div className="w-12 h-12 rounded-2xl bg-purple-100 text-purple-600 flex items-center justify-center mx-auto shadow-2xs">
                  <UploadCloud className="w-6 h-6" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-slate-800">
                    Drop your PRD or Requirement Specification here
                  </h3>
                  <p className="text-xs text-slate-400 mt-1">
                    Supports PDF, Markdown (.md), or Plaintext (.txt) up to 25MB
                  </p>
                </div>
                <button
                  type="button"
                  className="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-xl text-xs font-semibold shadow-2xs transition-colors inline-block"
                >
                  Browse Files
                </button>
              </>
            )}
          </div>
        </div>
      )}

      {/* Paste Spec Mode */}
      {mode === 'PASTE' && (
        <div className="space-y-3 bg-slate-50/60 p-4 rounded-2xl border border-slate-200">
          <label className="block text-xs font-semibold text-slate-700">
            Paste Requirements / User Stories Text
          </label>
          <textarea
            value={specText}
            onChange={(e) => setSpecText(e.target.value)}
            placeholder="# Core Requirements&#10;- Implement user authentication with OAuth2 and refresh tokens&#10;- Create real-time notification service via WebSockets&#10;- Build audit log export to CSV"
            rows={6}
            className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-xs font-mono bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 resize-none"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={isParsing || !specText.trim()}
              onClick={handleParseText}
              className="px-4 py-2 bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white rounded-xl text-xs font-semibold shadow-2xs transition-colors flex items-center gap-2"
            >
              {isParsing ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Synthesizing Backlog...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Deconstruct into Tasks</span>
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Prompt Mode */}
      {mode === 'PROMPT' && (
        <div className="space-y-3 bg-slate-50/60 p-4 rounded-2xl border border-slate-200">
          <label className="block text-xs font-semibold text-slate-700">
            AI Intent Prompt & Domain Scaffold
          </label>
          <textarea
            value={intentPrompt}
            onChange={(e) => setIntentPrompt(e.target.value)}
            placeholder="e.g. Let customers pay by card, send receipts by email, and keep a record of every paymentg."
            rows={4}
            className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-xs bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-purple-500/20 focus:border-purple-600 resize-none"
          />
          <div className="flex justify-end">
            <button
              type="button"
              disabled={isParsing || !intentPrompt.trim()}
              onClick={handleParsePrompt}
              className="px-4 py-2 bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white rounded-xl text-xs font-semibold shadow-2xs transition-colors flex items-center gap-2"
            >
              {isParsing ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Scaffolding Tasks...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Suggest starter tasks</span>
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Review Tasks Grid (Story Matrix style) */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
            <ListTodo className="w-4 h-4 text-purple-600" />
            Reviewed Backlog Tasks ({tasks.length})
          </span>
          <div className="flex items-center gap-2">
            {tasks.length > 0 && (
              <button
                type="button"
                onClick={() => onChange([])}
                className="text-xs text-slate-400 hover:text-red-600 transition-colors"
              >
                Clear all
              </button>
            )}
            <button
              type="button"
              onClick={handleAddNewTask}
              className="px-3 py-1 bg-purple-100 hover:bg-purple-200 text-purple-800 rounded-lg text-xs font-semibold flex items-center gap-1 shadow-2xs transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add Task</span>
            </button>
          </div>
        </div>

        {tasks.length > 0 ? (
          <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
            {tasks.map((task, idx) => {
              const isExpanded = expandedIndex === idx;

              return (
                <div
                  key={idx}
                  className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-2xs transition-all"
                >
                  <div className="p-3 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 flex-1 min-w-0">
                      <span className="text-[11px] font-mono text-slate-400 w-5">
                        #{idx + 1}
                      </span>
                      <input
                        type="text"
                        value={task.title}
                        onChange={(e) => handleUpdateTask(idx, { title: e.target.value })}
                        className="flex-1 text-xs font-semibold text-slate-800 bg-transparent border-none p-0 focus:outline-none focus:ring-0"
                        placeholder="Task title..."
                      />
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {/* Priority */}
                      <select
                        value={task.priority}
                        onChange={(e) => handleUpdateTask(idx, { priority: e.target.value as TaskPriority })}
                        className="px-2 py-0.5 rounded-md border border-slate-200 text-[11px] font-semibold bg-slate-50 text-slate-700 focus:outline-none"
                      >
                        <option value="LOW">LOW</option>
                        <option value="MEDIUM">MEDIUM</option>
                        <option value="HIGH">HIGH</option>
                        <option value="CRITICAL">CRITICAL</option>
                      </select>

                      {/* Assignee */}
                      <select
                        value={task.assigned_to_email || ''}
                        onChange={(e) => handleUpdateTask(idx, { assigned_to_email: e.target.value || undefined, assignment_receipt: undefined })}
                        title={task.assignment_receipt || (task.assigned_to_email ? 'Assigned manually' : 'Unassigned')}
                        className="px-2 py-0.5 rounded-md border border-slate-200 text-[11px] font-medium bg-slate-50 text-slate-700 focus:outline-none max-w-[120px] truncate"
                      >
                        <option value="">Unassigned</option>
                        {roster.map((m) => (
                          <option key={m.email} value={m.email}>
                            {m.name} ({m.role})
                          </option>
                        ))}
                      </select>

                      {/* Expand criteria toggle */}
                      <button
                        type="button"
                        onClick={() => setExpandedIndex(isExpanded ? null : idx)}
                        className="p-1 text-slate-400 hover:text-slate-600 rounded"
                        title="Acceptance criteria"
                      >
                        {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                      </button>

                      {/* Delete */}
                      <button
                        type="button"
                        onClick={() => handleDeleteTask(idx)}
                        className="p-1 text-slate-400 hover:text-red-600 rounded"
                        title="Remove task"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  {/* Expanded Acceptance Criteria */}
                  {isExpanded && (
                    <div className="bg-slate-50/70 border-t border-slate-100 p-3 space-y-2">
                      {task.assigned_to_email && (
                        <div className="text-[11px] text-slate-600 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5">
                          <span className="font-semibold text-slate-700">Why this assignee: </span>
                          {task.assignment_receipt || 'Assigned manually by you.'}
                        </div>
                      )}
                      <div className="flex items-center justify-between">
                        <span className="text-[11px] font-semibold text-slate-500">
                          Acceptance Criteria ({task.acceptance_criteria.length})
                        </span>
                        <button
                          type="button"
                          onClick={() => handleAddCriteria(idx)}
                          className="text-[11px] text-purple-600 hover:text-purple-700 font-semibold flex items-center gap-0.5"
                        >
                          <Plus className="w-3 h-3" />
                          <span>Add Criterion</span>
                        </button>
                      </div>

                      {task.acceptance_criteria.map((crit, cIdx) => (
                        <div key={cIdx} className="flex items-center gap-2">
                          <Check className="w-3 h-3 text-emerald-600 shrink-0" />
                          <input
                            type="text"
                            value={crit}
                            onChange={(e) => {
                              const updated = [...task.acceptance_criteria];
                              updated[cIdx] = e.target.value;
                              handleUpdateTask(idx, { acceptance_criteria: updated });
                            }}
                            className="flex-1 px-2 py-1 rounded-md border border-slate-200 text-xs bg-white text-slate-800 focus:outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => handleRemoveCriteria(idx, cIdx)}
                            className="text-slate-300 hover:text-red-500"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          <div className="p-6 bg-slate-50/40 rounded-2xl border border-dashed border-slate-200 text-center">
            <Layers className="w-7 h-7 text-slate-300 mx-auto mb-1.5" />
            <p className="text-xs text-slate-500">
              No tasks synthesized yet. Upload a PRD, paste a specification, or click <strong>Add Task</strong> above.
            </p>
          </div>
        )}
      </div>
    </div>
  );
};
