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
