"use client";

import dynamic from "next/dynamic";
import type { DashboardZone } from "@/lib/api";

const ZoneMap = dynamic(() => import("@/components/ZoneMap"), {
  ssr: false,
  loading: () => <div className="map-loading">Xarita yuklanmoqda…</div>,
});

export default function MapPanel(props: {
  zones: DashboardZone[];
  selectedZoneId: string | null;
  onSelect: (zoneId: string) => void;
}) {
  return (
    <div className="map-frame" aria-label="Gaz geozonalari xaritasi">
      {props.zones.length ? (
        <ZoneMap {...props} />
      ) : (
        <div className="map-empty">
          Hudud geometriyasi hali kiritilmagan
        </div>
      )}
    </div>
  );
}