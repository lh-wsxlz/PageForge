import componentDocument from "@contracts/components.json";

import type { ComponentManifest } from "@/types/page";

export const componentManifests =
  componentDocument.components as ComponentManifest[];

export const componentByName = new Map(
  componentManifests.map((component) => [component.name, component]),
);

