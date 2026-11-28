# Proves reals del validador i del verificador (novembre de 2026)

Primer test amb declaracions reals de polítics (campanya de les eleccions generals del 29N). Objectiu: veure si DADA
**detecta** les afirmacions verificables, **tria la sèrie oficial correcta** i dona un **veredicte raonable**, i comparar-ho
amb verificadors independents (Newtral, Maldita, Verificat, Politicheck).

> Abast actual de DADA (28-11-2026): atur (Espanya, Catalunya, UE-27), IPC (Espanya, Catalunya), PIB, preu de l'habitatge (IPV), lloguer (IPC),
> renda neta per persona i per llar, població total, població estrangera i nascuda a l'estranger, ocupats (EPA), deute públic i lleis
> (BOE/DOGC). Encara surten com a **«No verificable»**: renda *real* / poder adquisitiu, pensions, afiliació, salaris i dèficit. No és un
> error, és honestedat: anota-ho al feedback.

## Dades oficials de referència (per jutjar els veredictes)

| Indicador | Valor oficial | Font |
|---|---|---|
| Taxa d'atur EPA, 3r trimestre 2026 | **10,18 %** (2.591.200 aturats; 22,85 M d'ocupats) | [INE, EPA 3T 2026](https://www.ine.es/dyngs/Prensa/EPA3T26.htm) |
| IPC interanual, octubre 2026 | **4,9 %** (subjacent 3,1 %) | [INE, IPC octubre 2026](https://www.ine.es/dyngs/Prensa/es/adIPC1026.htm) |
| Deute públic, setembre 2026 | **100,3 % del PIB** (1,77 bilions €); agost: 99,7 % | Banc d'Espanya ([Euronews](https://es.euronews.com/2026/11/17/deuda-publica-espana-record-septiembre-2026-177-billones-1003-pib)) |
| Població de Catalunya, 1-1-2026 | **8.210.710** (provisional) | [Idescat](https://idescat.cat/novetats/?id=5551) |

## Casos

### Resultats de DADA a producció (28-11-2026, després de corregir les sèries de l'INE)

| Frase | Veredicte de DADA | Comentari |
|---|---|---|
| «La tasa de paro ha bajado del 10 % por primera vez en 17 años.» | **Enganyós** (10 % vs 10,18 % al 2026T3; tendència contrària) | Correcte amb l'última dada; la frase era certa el febrer de 2026 (sense període → DADA compara amb l'última) |
| «El paro está por encima del 12 %.» | **Enganyós** (10,18 %) | Correcte |
| «… la tasa de paro fue del 10,18 % en el tercer trimestre de 2026.» | **Verdader** | Correcte |
| «L'atur a Catalunya és del 8,3 % el tercer trimestre de 2026.» | **Verdader** (INE, EPA452504) | Nou: abans no es podia verificar |
| «La inflación está en el 4,9 %.» | **Dada imprecisa** (última dada: novembre 2026 = 4,1 %) | Correcte amb l'última dada; era cert a l'octubre |
| «La deuda pública ya supera el 100 % del PIB.» | **Falta context** (101,4 %, 2026T2) | Raonable: sense període |

Errors coneguts del nucli (`pipeline/`, pendents de decisió): «octubre de 2026» es llegeix com a any; «des de febrer de 2023» es pren
com a període; «renda real … per sobre de la inflació» es compara amb l'IPC (hauria de ser «No verificable»).

### 1. Text enganxat (pestanya **Text** del validador, o el **Verificador**)
Enganxa cada frase (o totes juntes). Resultat esperat entre claudàtors.

1. «La tasa de paro ha bajado del 10 % por primera vez en 17 años.» *(Sánchez, sessió de control, febrer 2026)*
   → amb l'EPA del 3T 2026 (10,18 %), **Enganyós / Dada imprecisa** segons el període; sense període explícit, **Falta context**.
2. «La inflación está en el 4,9 %, la más alta desde febrero de 2023.» → **Verdader** (IPC octubre 2026).
3. «La deuda pública ya supera el 100 % del PIB.» → **Verdader** amb el setembre (100,3 %); si DADA agafa l'agost (99,7 %), **Dada imprecisa**.
4. «Catalunya ja té més de 8,2 milions d'habitants.» → **Verdader** (8,21 M a 1-1-2026).
5. «El paro está por encima del 12 %.» → **Enganyós** (frase inventada per controlar que DADA detecta l'error).
6. «La renta real de los hogares ha subido un 10 % por encima de la inflación en ocho años.» *(Sánchez, debat a quatre)*
   → **No verificable** (indicador de l'OCDE que DADA encara no té).

### 2. Vídeo: debat a quatre del 26-11-2026 (pestanya **Vídeo**)
- Vídeo: el directe que van publicar [Público](https://www.publico.es/politica/debate-cuatro-elecciones-generales-29n-directo.html) i [La Región](https://www.laregion.es/espana/directo-debate-cuatro-rtve-sanchez_1_20261126-4509858.html) (també al canal de YouTube de RTVE).
- DADA no descarrega subtítols de YouTube: a YouTube, «… Més» → **Mostra la transcripció**, copia-la (amb les marques de temps) i enganxa-la a la pestanya Vídeo juntament amb l'URL del vídeo. Cada afirmació sortirà amb el seu segon.
- Compara el resultat amb:
  [Newtral](https://www.newtral.es/verificacion-directo-debate-a-cuatro-elecciones-29n/20261126/) ·
  [Maldita](https://maldita.es/desinfo/20261126/verificaciones-del-debate-a-cuatro-para-las-elecciones-del-29n/) ·
  [Verificat](https://www.verificat.cat/es/debate-29n-verificaciones/) ·
  [Politicheck](https://politicheck.es/29n-verificaciones-campana) ·
  [mapaelectoral.es](https://mapaelectoral.es/actualidad/verificacion-debate-a-cuatro-datos-29n/)
- Afirmacions que haurien d'aparèixer: inflació per sota del 3 % abans de la guerra (Sánchez) i per sobre de la mitjana europea (Feijóo); deute sobre el PIB; creixement del 2,7 % (fora d'abast → No verificable).

### 3. URL d'una notícia (pestanya **URL**; cal el token d'administració)
1. Declaracions oficials: [Sánchez: «la tasa de paro ya baja del 10 %»](https://www.lamoncloa.gob.es/presidente/actividades/Paginas/2026/110226-sanchez-sesion-control-congreso.aspx) (La Moncloa).
2. Notícia amb dades: [El paro sube hasta el 10,18 % en el tercer trimestre](https://www.elespanol.com/invertia/economia/empleo/20261027/paro-sube-tercer-trimestre-ano-millones-ocupados-epa/1003744435882_0.html) (El Español).
3. Català: [Catalunya arriba als 8,23 milions d'habitants](https://naciodigital.cat/societat/catalunya-arriba-als-823-milions-dhabitants.html) (Nació Digital).
4. Verificació del debat de laSexta (13-11): [Newtral](https://www.newtral.es/verificacion-debate-directo-electoral-lasexta/20261113/) — conté afirmacions de diversos candidats sobre deute (553.194 M€ des del 2018; +1,6 punts sobre el PIB).

Si una pàgina té mur de pagament o bloqueja robots, DADA ho ha de dir i proposar enganxar el text (no és un error).

## Plantilla de feedback
Per a cada cas: **què esperaves**, **què ha dit DADA** (veredicte, sèrie i valor oficial), **si la frase detectada és la bona**,
**si hi falten afirmacions** i **què milloraries de la pantalla**.
