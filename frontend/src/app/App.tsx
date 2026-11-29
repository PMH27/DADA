import { lazy } from "react";
import { Route, Routes } from "react-router-dom";

import { LabelReviewPage } from "../features/ailab/LabelReviewPage";
import { CapturePage } from "../features/capture/CapturePage";
import { ClaimDetailPage } from "../features/factcheck/ClaimDetailPage";
import { VerifierPage } from "../features/factcheck/VerifierPage";
import { BlindspotPage } from "../features/press/BlindspotPage";
import { HeadlinesPage } from "../features/press/HeadlinesPage";
import { OutletsPage } from "../features/press/OutletsPage";
import { TopicsPage } from "../features/press/TopicsPage";
import { ActorPage } from "../features/trackrecord/ActorPage";
import { TrackRecordPage } from "../features/trackrecord/TrackRecordPage";
import { TransparencyPage } from "../features/transparency/TransparencyPage";
import { ValidatorPage } from "../features/validator/ValidatorPage";
import { Placeholder } from "../shared/ui/Placeholder";
import { Layout } from "./Layout";

// Les pantalles amb gràfics (Recharts) es carreguen sota demanda
const FramingPage = lazy(() => import("../features/press/FramingPage").then((m) => ({ default: m.FramingPage })));
const SearchPage = lazy(() => import("../features/search/SearchPage").then((m) => ({ default: m.SearchPage }))); // Recharts: a part
const TopicDetailPage = lazy(() => import("../features/press/TopicDetailPage").then((m) => ({ default: m.TopicDetailPage })));

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HeadlinesPage />} />
        <Route path="mitjans" element={<OutletsPage />} />
        <Route path="captura" element={<CapturePage />} />
        <Route path="temes" element={<TopicsPage />} />
        <Route path="temes/:id" element={<TopicDetailPage />} />
        <Route path="blindspot" element={<BlindspotPage />} />
        <Route path="framing" element={<FramingPage />} />
        <Route path="verificador" element={<VerifierPage />} />
        <Route path="verificador/:id" element={<ClaimDetailPage />} />
        <Route path="hemeroteca" element={<TrackRecordPage />} />
        <Route path="hemeroteca/:slug" element={<ActorPage />} />
        <Route path="transparencia" element={<TransparencyPage />} />
        <Route path="ia-local" element={<LabelReviewPage />} />
        <Route path="validador" element={<ValidatorPage />} />
        <Route path="cercador" element={<SearchPage />} />
        <Route path="debat-tv" element={<Placeholder title="Debat TV · Segona pantalla" note="Targetes de verificació en temps real." phase="Fase 3" />} />
        <Route path="*" element={<Placeholder title="No trobat" note="Aquesta pàgina no existeix." phase="" />} />
      </Route>
    </Routes>
  );
}
