import { WorkflowProgress } from "../../../components/WorkflowProgress";

export default async function WorkflowRunPage({
  params
}: {
  params: Promise<{ runId: string }>;
}) {
  const { runId } = await params;
  return (
    <main className="grid">
      <WorkflowProgress runId={runId} />
    </main>
  );
}
