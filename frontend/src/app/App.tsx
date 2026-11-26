import { Route, Routes } from "react-router-dom";

import { HeadlinesPage } from "../features/press/HeadlinesPage";
import { OutletsPage } from "../features/press/OutletsPage";
import { Placeholder } from "../shared/ui/Placeholder";
import { Layout } from "./Layout";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HeadlinesPage />} />
        <Route path="mitjans" element={<OutletsPage />} />
        <Route path="temes" element={<Placeholder title="Temes" note="Agrupació temàtica de notícies per clústers." phase="Fase 1 · Bloc 2" />} />
        <Route path="blindspot" element={<Placeholder title="Blindspot Radar" note="Temes coberts en un extrem de l'espectre i ignorats a l'altre." phase="Fase 1 · Bloc 2" />} />
        <Route path="framing" element={<Placeholder title="Termòmetre de framing" note="To del titular, càrrega emocional i actors citats." phase="Fase 1 · Bloc 2" />} />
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
