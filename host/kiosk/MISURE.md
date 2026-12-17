# Misure del display (H-01 e H-04)

Raspberry Pi 5, display 1024×600 a 60 Hz, X di lightdm, Chromium 156. Prove del 16 e 17 dicembre 2026 con la pagina in `tools/testpage`, 15 secondi per scenario. La pagina imita schede, ombre e cambio pagina dell'interfaccia, ma non è l'interfaccia.

`DrawFrame` è l'intervallo tra due fotogrammi disegnati, letto dalla traccia di Chromium. A 60 Hz il valore ideale è 16,67 ms.

## Sull'host o in un container

Scenario "tutto": animazioni CSS e cambio pagina insieme. "6 pagine" usa sei pagine di schede.

| Variante | Prova | fps | DrawFrame p95 | DrawFrame max | Persi | CPU (un core) |
|---|---|---|---|---|---|---|
| host | 1 | 60,0 | 17,65 ms | 19,41 ms | 0 | 82% |
| host | 2 | 60,0 | 17,50 ms | 29,23 ms | 0 | 82% |
| host | 3 | 60,0 | 17,27 ms | 26,90 ms | 0 | 73% |
| host, 6 pagine | 1 | 60,0 | 17,45 ms | 27,22 ms | 0 | 104% |
| host, 6 pagine | 2 | 60,0 | 17,43 ms | 25,86 ms | 0 | 94% |
| host, 6 pagine | 3 | 60,0 | 17,52 ms | 22,73 ms | 0 | 95% |
| container | 1 | 60,0 | 17,41 ms | 18,36 ms | 0 | 80% |
| container | 2 | 60,0 | 17,78 ms | 24,87 ms | 0 | 81% |
| container | 3 | 60,0 | 18,38 ms | 23,12 ms | 0 | 73% |
| container, 6 pagine | 1 | 60,0 | 17,46 ms | 19,59 ms | 0 | 102% |
| container, 6 pagine | 2 | 59,7 | 20,00 ms | 25,17 ms | 5 | 101% |
| container, 6 pagine | 3 | 60,0 | 18,49 ms | 33,19 ms | 0 | 90% |

Le due varianti vanno allo stesso modo: le differenze stanno dentro quelle tra una prova e l'altra. Resta la scelta dell'host, che non ha bisogno di condividere lo schermo X e la GPU con un container e usa Chromium aggiornato da apt. X e Chromium insieme in un container non sono stati provati.

## Opzioni di Chromium

Scenario "tutto", sull'host.

| Opzioni | Rasterizzazione | DrawFrame p95 | DrawFrame max | CPU |
|---|---|---|---|---|
| `--enable-gpu-rasterization --ignore-gpu-blocklist` | GPU | 17,27–17,65 ms | 29,23 ms | 73–82% |
| nessuna | software | 17,41–17,70 ms | 28,62 ms | 80–83% |
| come la prima, più `--enable-zero-copy` | GPU | 17,65 ms | 25,51 ms | 83% |
| GPU spenta | software | 17,55 ms | 21,49 ms | 112% |

Con questa pagina la rasterizzazione su GPU non cambia in modo chiaro i fotogrammi. Senza GPU il display resta a 60 fps ma usa circa un terzo di CPU in più. Le due opzioni restano attive perché non peggiorano niente.

## Cosa manca

Le misure con il dito sull'interfaccia vera (H-02) e quelle con il carico degli altri servizi al massimo, per esempio la voce mentre trascrive.

## Ripetere le prove

Da root, con lightdm attivo e il kiosk fermo:

```sh
cd host/kiosk/tools
G="--enable-gpu-rasterization --ignore-gpu-blocklist"
sh confronto.sh host host "$G"
sh confronto.sh container container "$G"
python3 tabella.py /tmp/luma-kt/risultati/*.json
```
