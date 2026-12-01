import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ListChecks } from 'lucide-react';
import { Card, CardHeader, EmptyState, ErrorState, LoadingBlock, PageHeader, Progress, Tabs } from '@/components/ui';
import { BorrowLocked, JobStatusBadge, SubmitJobForm } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints, type JobStatus } from '@/lib/api';
import { credits, dateTime, duration } from '@/lib/format';

type Filter = 'all' | JobStatus;

export function JobsPage() {
  const navigate = useNavigate();
  const jobs = useApi(endpoints.jobs);
  const summary = useApi(endpoints.credits);
  const workloads = useApi(endpoints.workloads);
  const [filter, setFilter] = useState<Filter>('all');

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: 0, pending: 0, running: 0, completed: 0, failed: 0, cancelled: 0 };
    for (const j of jobs.data ?? []) {
      c.all += 1;
      c[j.status] += 1;
    }
    return c;
  }, [jobs.data]);
  const visible = (jobs.data ?? []).filter((j) => filter === 'all' || j.status === filter);

  return (
    <div className="space-y-6">
      <PageHeader title="My Jobs" description="Borrow compute from other members’ machines. Each job is split into tasks, run on peers, verified, and only then paid for." />

      <Card>
        <CardHeader title="Submit a job" description="Runs on any available peer machine. To pick a specific machine, open it in the marketplace." />
        {summary.loading || workloads.loading ? (
          <LoadingBlock />
        ) : summary.error || workloads.error ? (
          <ErrorState message={summary.error ?? workloads.error ?? ''} onRetry={() => { summary.reload(); workloads.reload(); }} />
        ) : !summary.data?.borrow_unlocked ? (
          <BorrowLocked summary={summary.data} />
        ) : (
          <div className="p-5">
            <SubmitJobForm workloads={workloads.data ?? []} summary={summary.data} />
          </div>
        )}
      </Card>

      <Card>
        <div className="px-5 pt-3">
          <Tabs
            value={filter}
            onChange={setFilter}
            options={[
              { value: 'all', label: 'All', count: counts.all },
              { value: 'pending', label: 'Queued', count: counts.pending },
              { value: 'running', label: 'Running', count: counts.running },
              { value: 'completed', label: 'Completed', count: counts.completed },
              { value: 'failed', label: 'Failed', count: counts.failed },
              { value: 'cancelled', label: 'Cancelled', count: counts.cancelled },
            ]}
          />
        </div>
        {jobs.loading ? (
          <LoadingBlock />
        ) : jobs.error ? (
          <ErrorState message={jobs.error} onRetry={jobs.reload} />
        ) : visible.length === 0 ? (
          <EmptyState icon={ListChecks} title={filter === 'all' ? 'No jobs yet' : 'No jobs in this state'} description={filter === 'all' ? 'Jobs you submit will appear here with their status, cost and results.' : undefined} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-line">
                <tr>
                  <th className="th">Job</th>
                  <th className="th">Status</th>
                  <th className="th">Progress</th>
                  <th className="th">Machines</th>
                  <th className="th text-right">Cost</th>
                  <th className="th text-right">Duration</th>
                  <th className="th">Submitted</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {visible.map((j) => (
                  <tr key={j.id} onClick={() => navigate(`/jobs/${j.id}`)} className="cursor-pointer hover:bg-panel/60">
                    <td className="td">
                      <p>{j.workload_title}</p>
                      <p className="font-mono text-xs text-muted">{j.id.slice(0, 8)}</p>
                    </td>
                    <td className="td"><JobStatusBadge status={j.status} /></td>
                    <td className="td min-w-[8rem]">
                      <Progress value={(j.completed_tasks / j.total_tasks) * 100} tone={j.status === 'completed' ? 'success' : 'accent'} className="h-1.5" />
                      <p className="mt-1 text-xs tabular-nums text-muted">{j.completed_tasks}/{j.total_tasks} tasks</p>
                    </td>
                    <td className="td font-mono text-xs text-muted">{j.assigned_machines.join(', ') || (j.target_machine_public_id ? `→ ${j.target_machine_public_id}` : '—')}</td>
                    <td className="td text-right tabular-nums">{credits(j.credit_cost)}</td>
                    <td className="td text-right tabular-nums text-muted">{duration(j.duration_seconds)}</td>
                    <td className="td text-muted">{dateTime(j.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
