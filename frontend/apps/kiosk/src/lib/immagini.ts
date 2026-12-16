// Immagini preparate da scripts/prepara-immagini.mjs (src/assets/generati).
// Vite le copia in dist con un nome che cambia a ogni modifica.

import pareteSpenta from '../assets/generati/parete-spenta.webp';
import pareteTinta from '../assets/generati/parete-tinta.webp';
import pareteOnda from '../assets/generati/parete-onda.webp';
import pareteRespiro from '../assets/generati/parete-respiro.webp';
import pareteArcobaleno from '../assets/generati/parete-arcobaleno.webp';
import pareteFuoco from '../assets/generati/parete-fuoco.webp';
import pareteScia from '../assets/generati/parete-scia.webp';
import pareteScintille from '../assets/generati/parete-scintille.webp';
import pareteTramonto from '../assets/generati/parete-tramonto.webp';
import pareteStriscia from '../assets/generati/parete-striscia.webp';

import luceTinta from '../assets/generati/luce/tinta.webp';
import luceOnda from '../assets/generati/luce/onda.webp';
import luceArcobaleno from '../assets/generati/luce/arcobaleno.webp';
import luceScia from '../assets/generati/luce/scia.webp';
import luceTramonto from '../assets/generati/luce/tramonto.webp';
import fuoco1 from '../assets/generati/luce/fuoco1.webp';
import fuoco2 from '../assets/generati/luce/fuoco2.webp';
import fuoco3 from '../assets/generati/luce/fuoco3.webp';
import scintille1 from '../assets/generati/luce/scintille1.webp';
import scintille2 from '../assets/generati/luce/scintille2.webp';
import scintille3 from '../assets/generati/luce/scintille3.webp';
import scintille4 from '../assets/generati/luce/scintille4.webp';

import aloneTinta from '../assets/generati/maschere/tinta-alone.webp';
import nucleoTinta from '../assets/generati/maschere/tinta-nucleo.webp';
import aloneOnda from '../assets/generati/maschere/onda-alone.webp';
import nucleoOnda from '../assets/generati/maschere/onda-nucleo.webp';
import aloneScia from '../assets/generati/maschere/scia-alone.webp';
import nucleoScia from '../assets/generati/maschere/scia-nucleo.webp';
import mascheraPareteTinta from '../assets/generati/maschere/parete-tinta.webp';
import mascheraPareteOnda from '../assets/generati/maschere/parete-onda.webp';
import mascheraPareteRespiro from '../assets/generati/maschere/parete-respiro.webp';
import mascheraPareteScia from '../assets/generati/maschere/parete-scia.webp';

import ingressoGrande from '../assets/generati/ingresso-grande.webp';
import ingressoScheda from '../assets/generati/ingresso-scheda.webp';
import ingressoMini from '../assets/generati/ingresso-mini.webp';
import nodo from '../assets/generati/nodo.webp';

import type { IdEffetto } from './effetti';

export const fotoParete: Record<IdEffetto | 'spenta', string> = {
  spenta: pareteSpenta,
  tinta: pareteTinta,
  onda: pareteOnda,
  respiro: pareteRespiro,
  arcobaleno: pareteArcobaleno,
  fuoco: pareteFuoco,
  scia: pareteScia,
  scintille: pareteScintille,
  tramonto: pareteTramonto,
};

export const mascheraParete: Partial<Record<IdEffetto, string>> = {
  tinta: mascheraPareteTinta,
  onda: mascheraPareteOnda,
  respiro: mascheraPareteRespiro,
  scia: mascheraPareteScia,
};

export const baseStriscia = pareteStriscia;

export interface Strato {
  src: string;
  w: number;
  /** maschere per i colori diversi dall'arancio */
  alone?: string;
  nucleo?: string;
}

export const strati = {
  tinta: { src: luceTinta, w: 880, alone: aloneTinta, nucleo: nucleoTinta },
  onda: { src: luceOnda, w: 1216, alone: aloneOnda, nucleo: nucleoOnda },
  arcobaleno: { src: luceArcobaleno, w: 1760 },
  scia: { src: luceScia, w: 960, alone: aloneScia, nucleo: nucleoScia },
  tramonto: { src: luceTramonto, w: 1280 },
  fuoco: [fuoco1, fuoco2, fuoco3].map((src) => ({ src, w: 880 })),
  scintille: [scintille1, scintille2, scintille3, scintille4].map((src) => ({ src, w: 880 })),
} satisfies Record<string, Strato | Strato[]>;

export const telecamera = { grande: ingressoGrande, scheda: ingressoScheda, mini: ingressoMini };
export const fotoNodo = nodo;
