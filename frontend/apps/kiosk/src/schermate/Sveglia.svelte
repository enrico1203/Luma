<script lang="ts">
  // Sveglia che suona: ora, etichetta, "Posponi" e "Ferma". L'audio arriverà
  // con l'uscita audio (H-05): per ora la sveglia è solo visiva.
  import { Pulsante } from '@luma/ui';
  import type { Alarm } from '@luma/api-client';
  import Livello from '../componenti/Livello.svelte';
  import { luma } from '../lib/luma.svelte';
  import { orologio } from '../lib/orologio.svelte';

  interface Props {
    sveglia: Alarm | null;
  }
  let { sveglia }: Props = $props();
  let attesa = $state<'posponi' | 'ferma' | null>(null);

  const ora = $derived(orologio.adesso.toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' }));

  async function azione(tipo: 'posponi' | 'ferma') {
    if (!sveglia || attesa) return;
    attesa = tipo;
    try {
      if (tipo === 'posponi') await luma.client.alarms.snooze(sveglia.id, 9);
      else await luma.client.alarms.dismiss(sveglia.id);
    } catch {
      luma.avviso('La sveglia non ha risposto. Riprova.', 'errore');
    } finally {
      attesa = null;
    }
  }
</script>

<Livello aperto={!!sveglia} etichetta="Sveglia" z={90}>
  <div class="sveglia">
    <span class="impulso" aria-hidden="true"></span>
    <span class="ora">{ora}</span>
    <span class="etichetta">{sveglia?.label || 'Sveglia'}</span>
    <div class="azioni">
      <Pulsante onclick={() => azione('posponi')} attesa={attesa === 'posponi'} largo>Posponi di 9 minuti</Pulsante>
      <Pulsante variante="primario" onclick={() => azione('ferma')} attesa={attesa === 'ferma'} largo>Ferma</Pulsante>
    </div>
  </div>
</Livello>

<style>
  .sveglia {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    overflow: hidden;
  }
  .impulso {
    position: absolute;
    width: 520px;
    height: 520px;
    border-radius: 50%;
    background: var(--luma-alpha-accent-18);
    animation: impulso 2.4s ease-in-out infinite;
    will-change: transform, opacity;
  }
  @keyframes impulso {
    0%, 100% { transform: scale(0.8); opacity: 0.5; }
    50% { transform: scale(1); opacity: 1; }
  }
  .ora {
    position: relative;
    font-size: 120px;
    font-weight: 800;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }
  .etichetta {
    position: relative;
    font-size: 24px;
    font-weight: 700;
    color: var(--luma-alpha-text-70);
  }
  .azioni {
    position: relative;
    display: flex;
    gap: 16px;
    margin-top: 32px;
    width: 560px;
  }
  .azioni :global(*) {
    flex: 1;
  }
</style>
