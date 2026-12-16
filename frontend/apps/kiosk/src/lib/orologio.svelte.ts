// Un solo orologio per tutto il kiosk, aggiornato all'inizio di ogni minuto:
// l'ora sul display non cambia più spesso, quindi non serve ridisegnare.

class Orologio {
  adesso = $state(new Date());
  private timer: ReturnType<typeof setTimeout> | null = null;

  avvia() {
    const giro = () => {
      this.adesso = new Date();
      const ms = 60000 - (Date.now() % 60000) + 20;
      this.timer = setTimeout(giro, ms);
    };
    if (!this.timer) giro();
  }
}

export const orologio = new Orologio();
