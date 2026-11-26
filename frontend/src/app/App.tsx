import { lazy } from "react";
import { Route, Routes } from "react-router-dom";

import { BlindspotPage } from "../features/press/BlindspotPage";
import { HeadlinesPage } from "../features/press/HeadlinesPage";
import { OutletsPage } from "../features/press/OutletsPage";
import { TopicsPage } from "../features/press/TopicsPage";
import { Placeholder } from "../shared/ui/Placeholder";
import { Layout } from "./Layout";

// Les pantalles amb gràfics (Recharts) es carreguen sota demanda
const FramingPage = lazy(() => import("../features/press/FramingPage").then((m) => ({ default: m.FramingPage })));
const TopicDetailPage = lazy(() => import("../features/press/TopicDetailPage").then((m) => ({ default: m.TopicDetailPage })));

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HeadlinesPage />} />
        <Route path="mitjans" element={<OutletsPage />} />
        <Route path="temes" element={<TopicsPage />} />
        <Route path="temes/:id" element={<TopicDetailPage />} />
        <Route path="blindspot" element={<BlindspotPage />} />
        <Route path="framing" element={<FramingPage />} />
        <Route path="verificador" element={<Placeholder title="Verificador" note="Afirmacions factuals contrastades amb fonts oficials." phase="Fase 1 · Bloc 3" />} />
        <Route path="hemeroteca" element={<Placeholder title="Hemeroteca" note="Declaracions i votacions per actor; possibles contradiccions." phase="Fase 1 · Bloc 3" />} />
        <Route path="transparencia" element={<Placeholder title="Transparència" note="Metodologia, models d'IA i registre de decisions." phase="Fase 1 · Bloc 3" />} />
        <Route path="validador" element={<Placeholder title="Validador de notícies i vídeos" note="Enganxa una URL i obtén un informe amb fonts." phase="Fase 2" />} />
        <Route path="debat-tv" element={<Placeholder title="Debat TV · Segona pantalla" note="Targetes de verificació en temps real." phase="Fase 3" />} />
        <Route path="*" element={<Placeholder title="No trobat" note="Aquesta pàgina no existeix." phase="" />} />
      </Route>
    </Routes>
  );
}
