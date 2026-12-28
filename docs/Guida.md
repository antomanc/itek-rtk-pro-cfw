# iTek su Omarchy

Il servizio parte al login e legge la frequenza dal driver DRM. Free Sync2 deve restare attivo nel menu del monitor. Sul desktop è normale vedere VRR inattivo. Il profilo Hyprland lo richiede a schermo intero.

## Giochi

I comandi `refresh` richiedono [il servizio Hyprland opzionale](../examples/hyprland/README.md). Il controllo CPU e GPU in quell’esempio è disattivato per impostazione predefinita.

- `itek-ctl refresh auto` mantiene 144 Hz sul desktop, passa a 240 Hz per i giochi e aspetta 30 secondi alla chiusura prima di rientrare. Il primo e l'ultimo cambio possono ancora causare un breve nero.
- `itek-ctl refresh smooth` tiene 240 Hz anche sul desktop. Evita i cambi di modalità dovuti al profilo energetico. Il passaggio SDR/HDR può comunque interrompere brevemente il segnale.
- `itek-ctl refresh eco` tiene 144 Hz.
- `itek-ctl trim -6` abbassa di sei punti la curva automatica in caso di aloni chiari. `itek-ctl trim 0` ripristina la curva iniziale. Il guadagno dipende dalla mediana delle frequenze recenti, con aggiornamenti distanziati di almeno un secondo.
- `itek-ctl od auto` riattiva il controllo automatico dopo una regolazione manuale o una pausa.

## Immagine

- `itek-ctl save` memorizza le regolazioni attuali. `itek-ctl restore` richiama quelle salvate e `itek-ctl undo` annulla l'ultima modifica ai controlli immagine. Non modificano il profilo energetico.
- `itek-ctl profile neutral` imposta contrasto 50, gamma 2.2, livello del nero 80. `itek-ctl profile day` usa luminosità 75 e `itek-ctl profile night` usa 18. Sono punti di partenza senza misurazione colorimetrica.
- `itek-ctl brightness 45` varia solo la luminosità.
- `itek-hdr video.mkv` usa mpv a schermo intero e segnala lo spazio colore del video a Hyprland. Durante l'HDR il servizio sospende le correzioni SDR. Per configurare l’HDR automatico consulta [l’esempio Hyprland](../examples/hyprland/README.md).
- Per provare l'MPRT nativo eseguire `itek-ctl pause` e usare il menu fisico. Per tornare alla modalità iniziale lasciare MPRT spento, Free Sync2 acceso e usare `itek-ctl od auto`. Nessuna modifica alle temporizzazioni dei LED.

## Verifiche

- `itek-ctl status` confronta monitor e driver. `itek-ctl watch` legge la cadenza in tempo reale.
- `itek-scan 15` registra 15 secondi e mostra gli intervalli mediano, p95 e p99. Il CSV rimane in ~/.local/state/itek/scans. Misura intervalli di scansione, non latenza del mouse né tempi di risposta del pannello.
- `itek-pattern vrr` mostra tre velocità di movimento in 12 secondi. `itek-pattern motion` mostra bordi chiari e scuri su cinque sfondi. `itek-pattern levels` mostra i livelli 0–15 in alto, 240–255 in basso e una scala di grigi centrale. Esc chiude il test.

## Correzione SDR con Android

La [sonda iTek RAW](../optical_probe/android/README.md) ricava la risposta relativa dei grigi dalla fotocamera principale. La prima misura serve a generare la curva, la seconda a provarla sui campioni. Il [servizio Wayland](../optical_probe/wayland/README.md) è facoltativo e applica la curva all'intera uscita SDR del monitor associato. Durante l'HDR la sospende con un breve ritardo.

- `python3 ~/.local/share/itek/color.py status` confronta la curva attesa con quella del driver.
- `systemctl --user stop itek-color.service` toglie la curva per il confronto o per una nuova misura iniziale.
- `systemctl --user start itek-color.service` la ripristina.
- `systemctl --user disable --now itek-color.service` la disattiva anche ai prossimi accessi.
- `python3 optical_probe/android/measure.py --global-test --wait 120` misura la correzione già attiva senza applicarla due volte.

Il bianco resta quello del pannello. Per verificare D65 e Delta E serve uno strumento di riferimento. Le prossime prove sono nel [TODO](../TODO.md).
