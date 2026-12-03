import { useState } from 'react';
import { RefreshCw, Users } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, CopyBlock, EmptyState, ErrorState, LoadingBlock, PageHeader } from '@/components/ui';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage, type Circle } from '@/lib/api';
import { date } from '@/lib/format';
import { toast, useSession } from '@/lib/store';

export function CirclesPage() {
  const bump = useSession((s) => s.bump);
  const { data, error, loading, reload } = useApi(endpoints.circles);
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState<'create' | 'join' | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [leaving, setLeaving] = useState<Circle | null>(null);

  const run = async (kind: 'create' | 'join') => {
    setBusy(kind);
    setFormError(null);
    try {
      const c = kind === 'create' ? await endpoints.createCircle(name) : await endpoints.joinCircle(code);
      toast.success(kind === 'create' ? `Circle “${c.name}” created. Share the invite code with your friends.` : `You joined “${c.name}”.`);
      setName('');
      setCode('');
      bump();
      void reload();
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const leave = async () => {
    if (!leaving) return;
    try {
      await endpoints.leaveCircle(leaving.id);
      toast.success(leaving.role === 'owner' ? `“${leaving.name}” was deleted.` : `You left “${leaving.name}”.`);
      bump();
      void reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setLeaving(null);
    }
  };

  const rotate = async (c: Circle) => {
    try {
      await endpoints.rotateInvite(c.id);
      toast.success('New invite code created. The old one no longer works.');
      void reload();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Circles"
        description="Private groups for friends, family, a class or a team. Share machines only with your circle, and run jobs only on circle members' machines."
      />

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader title="Create a circle" />
          <form className="flex gap-2 p-5" onSubmit={(e) => { e.preventDefault(); void run('create'); }}>
            <input className="input" placeholder="e.g. Hostel B gamers" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} aria-label="Circle name" />
            <Button type="submit" loading={busy === 'create'} disabled={name.trim().length < 2}>Create</Button>
          </form>
        </Card>
        <Card>
          <CardHeader title="Join with an invite code" />
          <form className="flex gap-2 p-5" onSubmit={(e) => { e.preventDefault(); void run('join'); }}>
            <input className="input font-mono uppercase" placeholder="ABC123XY" value={code} maxLength={16} onChange={(e) => setCode(e.target.value)} aria-label="Invite code" />
            <Button type="submit" variant="secondary" loading={busy === 'join'} disabled={code.trim().length < 4}>Join</Button>
          </form>
        </Card>
      </div>
      {formError && <Alert tone="error">{formError}</Alert>}

      {loading ? (
        <LoadingBlock />
      ) : error ? (
        <Card><ErrorState message={error} onRetry={reload} /></Card>
      ) : !data?.length ? (
        <Card><EmptyState icon={Users} title="No circles yet" description="Create one and share its invite code, or join a friend's circle." /></Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.map((c) => (
            <Card key={c.id}>
              <CardHeader
                title={<span className="flex items-center gap-2">{c.name}{c.role === 'owner' && <Badge tone="accent">Owner</Badge>}</span>}
                description={`${c.members.length} member${c.members.length === 1 ? '' : 's'} · ${c.machines_shared} machine${c.machines_shared === 1 ? '' : 's'} shared · created ${date(c.created_at)}`}
                action={<Button size="sm" variant="ghost" onClick={() => setLeaving(c)}>{c.role === 'owner' ? 'Delete' : 'Leave'}</Button>}
              />
              <div className="space-y-4 p-5">
                {c.invite_code && (
                  <div className="flex items-end gap-2">
                    <div className="flex-1"><CopyBlock label="Invite code" value={c.invite_code} /></div>
                    {c.role === 'owner' && (
                      <Button size="sm" variant="ghost" onClick={() => rotate(c)} title="New invite code"><RefreshCw className="h-4 w-4" /></Button>
                    )}
                  </div>
                )}
                <ul className="divide-y divide-line rounded-md border border-line">
                  {c.members.map((m) => (
                    <li key={m.user_id} className="flex items-center justify-between px-3 py-2 text-sm">
                      <span className="text-fg">{m.full_name}{m.role === 'owner' && <span className="ml-2 text-xs text-muted">owner</span>}</span>
                      <span className="text-xs text-muted">{m.machines_shared ? `${m.machines_shared} machine${m.machines_shared === 1 ? '' : 's'}` : 'no machines shared'}</span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-muted">To share a machine only with this circle, open it in My Machines and choose “One circle only” in its marketplace listing.</p>
              </div>
            </Card>
          ))}
        </div>
      )}

      <ConfirmDialog
        open={!!leaving}
        title={leaving?.role === 'owner' ? `Delete “${leaving?.name}”?` : `Leave “${leaving?.name}”?`}
        message={leaving?.role === 'owner'
          ? 'The circle is removed for everyone. Machines shared only with it stop sharing until their owners choose again.'
          : 'Machines you shared only with this circle will stop sharing until you choose again.'}
        confirmLabel={leaving?.role === 'owner' ? 'Delete circle' : 'Leave circle'}
        danger
        onConfirm={leave}
        onClose={() => setLeaving(null)}
      />
    </div>
  );
}
