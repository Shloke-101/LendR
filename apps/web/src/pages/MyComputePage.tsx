import { useState } from 'react';
import { Cpu, HardDrive, PauseCircle, PlayCircle, Terminal } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { toggleNodeLending } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';

function formatGb(bytes: number): string {
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function MyComputePage() {
  const { myNodes, networkNodes, dashboard, user, refreshAll } = useAppStore();
  const [busyNodeId, setBusyNodeId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleToggle = async (nodeId: string, nextLending: boolean) => {
    setBusyNodeId(nodeId);
    setError(null);
    try {
      await toggleNodeLending(nodeId, nextLending);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update lending state.');
    } finally {
      setBusyNodeId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">My Compute</h1>
          <p className="text-sm text-slate-400">
            Live hardware telemetry from connected Python worker agents.
          </p>
        </div>
        <Badge tone="accent">
          Earned: {(dashboard?.lifetime_earned ?? 0).toLocaleString()} LP
        </Badge>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      {myNodes.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>No Worker Devices Connected Yet</CardTitle>
            <CardDescription>
              Start the Python worker agent on this computer or another trusted machine to
              detect CPU/RAM specs and connect via outbound WebSocket.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="rounded-xl border border-slate-800 bg-slate-950/80 p-4 font-mono text-xs text-blue-300">
              <div className="mb-2 flex items-center gap-2 text-slate-400">
                <Terminal className="h-4 w-4" />
                <span>Connect local worker from repository root:</span>
              </div>
              <code>
                .\start-worker.ps1 -Email &quot;{user?.email || 'you@lendr.dev'}&quot;
                -Password &quot;&lt;your-password&gt;&quot; -WorkerName &quot;my-workstation&quot;
              </code>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {myNodes.map((node) => {
            const isOnline = node.status === 'online' || node.status === 'busy';
            const statusTone =
              node.status === 'busy'
                ? 'accent'
                : node.status === 'online'
                  ? 'success'
                  : node.status === 'paused'
                    ? 'warning'
                    : 'danger';

            return (
              <Card key={node.id}>
                <CardHeader className="flex flex-row items-start justify-between space-y-0">
                  <div>
                    <div className="flex items-center gap-2">
                      <CardTitle className="text-base">{node.device_name}</CardTitle>
                      <Badge tone={statusTone}>{node.status.toUpperCase()}</Badge>
                    </div>
                    <CardDescription className="mt-1">
                      {node.operating_system} · {node.cpu_model}
                    </CardDescription>
                  </div>

                  <Button
                    size="sm"
                    variant={node.is_lending ? 'secondary' : 'primary'}
                    disabled={busyNodeId === node.id}
                    onClick={() => void handleToggle(node.id, !node.is_lending)}
                  >
                    {node.is_lending ? (
                      <>
                        <PauseCircle className="h-4 w-4 text-amber-400" />
                        <span>STOP LENDING</span>
                      </>
                    ) : (
                      <>
                        <PlayCircle className="h-4 w-4" />
                        <span>START LENDING</span>
                      </>
                    )}
                  </Button>
                </CardHeader>

                <CardContent className="space-y-4">
                  <div className="grid grid-cols-2 gap-3 text-xs">
                    <div className="rounded-xl border border-slate-800/80 bg-slate-900/50 p-3">
                      <div className="flex items-center gap-1.5 text-slate-400">
                        <Cpu className="h-3.5 w-3.5 text-blue-400" /> CPU Cores
                      </div>
                      <p className="mt-1 font-mono text-sm font-semibold text-white">
                        {node.cpu_cores} logical cores
                      </p>
                    </div>

                    <div className="rounded-xl border border-slate-800/80 bg-slate-900/50 p-3">
                      <div className="flex items-center gap-1.5 text-slate-400">
                        <HardDrive className="h-3.5 w-3.5 text-violet-400" /> RAM (Avail / Total)
                      </div>
                      <p className="mt-1 font-mono text-sm font-semibold text-white">
                        {formatGb(node.available_ram)} / {formatGb(node.total_ram)}
                      </p>
                    </div>
                  </div>

                  <div className="space-y-2.5 text-xs">
                    <div>
                      <div className="mb-1 flex justify-between text-slate-300">
                        <span>CPU Usage</span>
                        <span className="font-mono tabular-nums">{node.cpu_usage.toFixed(1)}%</span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-blue-500 transition-all"
                          style={{ width: `${Math.min(100, node.cpu_usage)}%` }}
                        />
                      </div>
                    </div>

                    <div>
                      <div className="mb-1 flex justify-between text-slate-300">
                        <span>RAM Usage</span>
                        <span className="font-mono tabular-nums">{node.ram_usage.toFixed(1)}%</span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-violet-500 transition-all"
                          style={{ width: `${Math.min(100, node.ram_usage)}%` }}
                        />
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3 text-xs text-slate-400">
                    <span>
                      Current Workload:{' '}
                      <strong className="text-slate-200">
                        {node.current_workload || (isOnline ? 'Idle (ready)' : 'Disconnected')}
                      </strong>
                    </span>
                    <span>
                      Last Heartbeat:{' '}
                      {node.last_heartbeat
                        ? new Date(node.last_heartbeat).toLocaleTimeString()
                        : 'Never'}
                    </span>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Network Worker Pool ({networkNodes.length} registered)</CardTitle>
          <CardDescription>
            All trusted devices registered on this coordinator.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {networkNodes.length === 0 ? (
            <p className="text-xs text-slate-500">No network nodes registered yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-4">Device</th>
                    <th className="py-2 pr-4">OS</th>
                    <th className="py-2 pr-4">Cores</th>
                    <th className="py-2 pr-4">CPU %</th>
                    <th className="py-2 pr-4">RAM %</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {networkNodes.map((n) => (
                    <tr key={n.id} className="text-slate-300">
                      <td className="py-2.5 pr-4 font-medium text-white">{n.device_name}</td>
                      <td className="py-2.5 pr-4">{n.operating_system}</td>
                      <td className="py-2.5 pr-4 font-mono">{n.cpu_cores}</td>
                      <td className="py-2.5 pr-4 font-mono">{n.cpu_usage.toFixed(1)}%</td>
                      <td className="py-2.5 pr-4 font-mono">{n.ram_usage.toFixed(1)}%</td>
                      <td className="py-2.5">
                        <Badge
                          tone={
                            n.status === 'online'
                              ? 'success'
                              : n.status === 'busy'
                                ? 'accent'
                                : 'default'
                          }
                        >
                          {n.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

