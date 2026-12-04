"use client";

import Link from "next/link";
import { useSandbox } from "@/components/app-state";
import { EventFeed } from "@/components/event-feed";
import { Strips } from "@/components/strips";
import { TopologyMap } from "@/components/topology";

export default function OverviewPage() {
  const { run, phase, topology } = useSandbox();

  return (
    <div className="mx-auto max-w-[1180px] space-y-8">
      {!run && phase === "ready" && (
        <section className="max-w-2xl">
          <h1 className="text-xl font-semibold">Break an order backend, then ask why</h1>
          <p className="mt-2">
            FaultGraph simulates a small order-processing system: an API, a queue, a worker and
            its stores. Start a scenario, watch its telemetry arrive on a virtual clock, and ask
            the investigator what is going on. It answers only from evidence you can open.
          </p>
          <Link href="/scenarios" className="btn btn-primary mt-4">
            Run your first incident
          </Link>
        </section>
      )}

      <section aria-labelledby="map">
        <h2 id="map" className="font-semibold">
          Order backend
        </h2>
        <p className="mb-3 text-[13px] text-dim">
          {topology ? `From the ${topology.source}. ` : ""}
          States come from the last three samples of each metric. Select a resource to filter the
          events below.
        </p>
        <TopologyMap />
      </section>

      {run && (
        <section aria-labelledby="metrics">
          <h2 id="metrics" className="mb-3 font-semibold">
            Metrics
          </h2>
          <Strips />
        </section>
      )}

      <section aria-labelledby="events">
        <h2 id="events" className="mb-2 font-semibold">
          Events
        </h2>
        <EventFeed />
      </section>
    </div>
  );
}
