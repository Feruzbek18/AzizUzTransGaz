"use client";

import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useMemo } from "react";
import { GeoJSON, MapContainer, TileLayer, useMap } from "react-leaflet";
import type { Feature, MultiPolygon, Polygon } from "geojson";

type Props = {
  regionName: string;
  districtName: string;
  geometry: GeoJSON.Polygon | GeoJSON.MultiPolygon | null;
};

function FitBoundary({ geometry }: { geometry: Props["geometry"] }) {
  const map = useMap();
  useEffect(() => {
    if (!geometry) return;
    const feature: Feature<Polygon | MultiPolygon> = {
      type: "Feature",
      properties: {},
      geometry,
    };
    const bounds = L.geoJSON(feature).getBounds();
    if (bounds.isValid()) map.fitBounds(bounds.pad(0.12), { maxZoom: 10 });
  }, [geometry, map]);
  return null;
}

export default function UzbekistanZoneMap({ regionName, districtName, geometry }: Props) {
  const feature = useMemo(
    () =>
      geometry
        ? {
            type: "Feature" as const,
            properties: { name: districtName },
            geometry,
          }
        : null,
    [districtName, geometry],
  );

  return (
    <div className="map-frame district-map">
      <MapContainer center={[41.55, 60.63]} zoom={6} minZoom={5} maxZoom={12} scrollWheelZoom>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitBoundary geometry={geometry} />
        {feature ? (
          <GeoJSON
            data={feature}
            style={{ color: "#16483d", weight: 3, fillColor: "#5da27b", fillOpacity: 0.3 }}
          />
        ) : null}
      </MapContainer>
      {geometry ? (
        <div className="district-map-label">
          {districtName}, {regionName}
        </div>
      ) : null}
    </div>
  );
}
