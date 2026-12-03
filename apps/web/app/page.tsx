import { ApiStatus } from "@/components/api-status";

export default function OverviewPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold">Overview</h1>
        <p className="mt-1 text-sm text-muted">
          Bootstrap shell. No scenario has been run yet.
        </p>
      </header>
      <ApiStatus />
    </div>
  );
}
