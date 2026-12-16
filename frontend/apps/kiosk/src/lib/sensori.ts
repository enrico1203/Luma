// Descrizioni a parole dei valori dei sensori, come nelle schermate.

export function umidita(v: number | undefined): string {
  if (v === undefined) return '';
  if (v < 30) return 'Secca';
  if (v <= 75) return 'Normale';
  return 'Umida';
}

export function pressioneTendenza(t: unknown): string {
  if (t === 'sale') return 'In aumento';
  if (t === 'scende') return 'In calo';
  return t === 'stabile' ? 'Stabile' : '';
}

export function luce(lux: number | undefined): string {
  if (lux === undefined) return '';
  if (lux < 10) return 'Buio';
  if (lux < 200) return 'Penombra';
  if (lux < 5000) return 'Luminoso';
  return 'Pieno sole';
}

export function uv(i: number | undefined): string {
  if (i === undefined) return '';
  if (i < 3) return 'Basso';
  if (i < 6) return 'Moderato';
  if (i < 8) return 'Alto';
  if (i < 11) return 'Molto alto';
  return 'Estremo';
}

/** Indice VOC (0–500, 100 = media delle ultime 24 ore) */
export function aria(voc: number | undefined): string {
  if (voc === undefined) return '';
  if (voc <= 150) return 'Buona';
  if (voc <= 250) return 'Discreta';
  if (voc <= 400) return 'Scarsa';
  return 'Pessima';
}

export function segnale(rssi: number | null | undefined): string {
  if (rssi === undefined || rssi === null) return 'Sconosciuto';
  if (rssi >= -95) return 'Buono';
  if (rssi >= -110) return 'Discreto';
  return 'Debole';
}

export const nomiSensori: Record<string, string> = {
  temperature: 'Temperatura',
  humidity: 'Umidità',
  pressure: 'Pressione',
  illuminance: 'Luce',
  uv_index: 'Raggi UV',
  voc_index: 'Qualità aria',
  motion: 'Movimento',
};

export const unitaSensori: Record<string, string> = {
  temperature: '°',
  humidity: '%',
  pressure: ' hPa',
  illuminance: ' lux',
  uv_index: '',
  voc_index: '',
};

export const iconeSensori = {
  temperature: 'climate',
  humidity: 'humidity',
  pressure: 'pressure',
  illuminance: 'light',
  uv_index: 'sun',
  voc_index: 'air',
  motion: 'motion',
} as const;
