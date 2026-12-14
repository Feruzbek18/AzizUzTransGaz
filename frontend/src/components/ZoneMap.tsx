"use client";

import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { GeoJSON, MapContainer, TileLayer, useMap } from "react-leaflet";
import type { FeatureCollection, GeoJsonProperties, Geometry } from "geojson";
import type { DashboardZone } from "@/lib/api";
import { useEffect } from "react";

type Props = {
  zones: DashboardZone[];
  selectedZoneId: string | null;
  onSelect: (zoneId: string) => void;
};

function FitZones({ data }: { data: FeatureCollection }) {
  const map = useMap();
  useEffect(() => {
    const bounds = L.geoJSON(data).getBounds();
    if (bounds.isValid()) map.fitBounds(bounds.pad(0.08), { maxZoom: 9 });
  }, [data, map]);
  return null;
}

export default function ZoneMap({ zones, selectedZoneId, onSelect }: Props) {
  const data: FeatureCollection<Geometry, GeoJsonProperties> = {
    type: "FeatureCollection",
    features: zones.map((zone) => ({
      type: "Feature",
      id: zone.zone_id,
      properties: { ...zone, selected: zone.zone_id === selectedZoneId },
      geometry: zone.boundary,
    })),
  };

  return (
    <MapContainer center={[41.2, 64.5]} zoom={6} minZoom={5} maxZoom={11} scrollWheelZoom={false}>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <FitZones data={data} />
      <GeoJSON
        data={data}
        style={(feature) => {
          const risk = feature?.properties?.risk_level as string | undefined;
          const selected = feature?.properties?.selected as boolean | undefined;
          const color = risk === "high" ? "#c85d4d" : risk === "elevated" ? "#dcaa50" : risk === "normal" ? "#4e9872" : "#8b9b94";
          return {
            color: selected ? "#173e35" : color,
            weight: selected ? 3 : 1.5,
            opacity: 0.9,
            fillColor: color,
            fillOpacity: selected ? 0.46 : 0.29,
          };
        }}
        onEachFeature={(feature, layer) => {
          const properties = feature.properties as DashboardZone | undefined;
          if (!properties) return;
          layer.bindTooltip(`${properties.name} · ${properties.code}`, { sticky: true });
          layer.on("click", () => onSelect(properties.zone_id));
        }}
      />
    </MapContainer>
  );
}