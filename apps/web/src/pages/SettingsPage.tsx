import { useEffect, useState, type FormEvent } from 'react';
import { Save } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { updateSettings, type UserSettingsData } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';

const DEFAULT_SETTINGS: UserSettingsData = {
  max_cpu_percent: 80,
  max_ram_percent: 90,
  idle_only_mode: false,
  start_automatically: false,
  battery_restrictions: true,
  temperature_restrictions: true,
};

export function SettingsPage() {
  const { settings, refreshAll } = useAppStore();
  const [form, setForm] = useState<UserSettingsData>(settings ?? DEFAULT_SETTINGS);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    if (settings) setForm(settings);
  }, [settings]);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setStatusMsg(null);
    try {
      await updateSettings(form);
      await refreshAll();
      setStatusMsg('Settings saved to PostgreSQL.');
    } catch {
      setStatusMsg('Failed to update settings.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Settings</h1>
        <p className="text-sm text-slate-400">
          Configure local safety limits and worker execution restrictions.
        </p>
      </div>

      <Card className="max-w-2xl">
        <CardHeader>
          <CardTitle>Resource &amp; Safety Guardrails</CardTitle>
          <CardDescription>
            Worker agents enforce CPU, RAM, and battery restrictions before running tasks.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="space-y-5">
            <div className="space-y-2">
              <div className="flex justify-between text-xs font-medium text-slate-300">
                <span>Maximum CPU Usage</span>
                <span className="font-mono text-blue-300">{form.max_cpu_percent}%</span>
              </div>
              <input
                type="range"
                min={10}
                max={100}
                value={form.max_cpu_percent}
                onChange={(e) =>
                  setForm({ ...form, max_cpu_percent: Number(e.target.value) })
                }
                className="w-full accent-blue-500"
              />
            </div>

            <div className="space-y-2">
              <div className="flex justify-between text-xs font-medium text-slate-300">
                <span>Maximum RAM Usage</span>
                <span className="font-mono text-violet-300">{form.max_ram_percent}%</span>
              </div>
              <input
                type="range"
                min={10}
                max={95}
                value={form.max_ram_percent}
                onChange={(e) =>
                  setForm({ ...form, max_ram_percent: Number(e.target.value) })
                }
                className="w-full accent-violet-500"
              />
            </div>

            <div className="space-y-3 border-t border-slate-800 pt-4 text-sm">
              {[
                {
                  key: 'idle_only_mode' as const,
                  label: 'Idle-only mode',
                  desc: 'Only accept compute chunks while workstation is idle.',
                },
                {
                  key: 'start_automatically' as const,
                  label: 'Start automatically',
                  desc: 'Prefer automatic lending resume on worker boot.',
                },
                {
                  key: 'battery_restrictions' as const,
                  label: 'Battery restrictions',
                  desc: 'Pause tasks when running on battery below 25%.',
                },
                {
                  key: 'temperature_restrictions' as const,
                  label: 'Temperature restrictions',
                  desc: 'Throttle workloads if thermal sensors report high heat.',
                },
              ].map((toggle) => (
                <label
                  key={toggle.key}
                  className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-800/80 bg-slate-900/40 px-4 py-3"
                >
                  <div>
                    <p className="font-medium text-slate-200">{toggle.label}</p>
                    <p className="text-xs text-slate-400">{toggle.desc}</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={form[toggle.key]}
                    onChange={(e) => setForm({ ...form, [toggle.key]: e.target.checked })}
                    className="h-4 w-4 accent-blue-500"
                  />
                </label>
              ))}
            </div>

            {statusMsg && <p className="text-xs text-emerald-300">{statusMsg}</p>}

            <Button type="submit" disabled={saving}>
              <Save className="h-4 w-4" />
              <span>{saving ? 'Saving...' : 'Save Settings'}</span>
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

