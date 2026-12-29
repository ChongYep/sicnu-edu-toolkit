import React from "react";
import { PdfExporter } from "./components/PdfExporter";
import { ScheduleWidget } from "./components/ScheduleWidget";

export default function App(): React.ReactElement {
  const mode = new URLSearchParams(window.location.search).get("window");
  if (mode === "exporter") {
    return <PdfExporter />;
  }
  return <ScheduleWidget />;
}
