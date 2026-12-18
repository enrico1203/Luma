<script lang="ts">
  // Calendario del mese: oggi in arancione, un punto nei giorni con impegni.
  import type { CardSize } from '@luma/api-client';
  import { luma } from '../../lib/luma.svelte';
  import { orologio } from '../../lib/orologio.svelte';
  import { giornoSettimana, maiuscola, ora } from '../../lib/formato';
  import { impegni } from '../../lib/impegni';
  import { settimaneMese } from '../../lib/widget';

  interface Props {
    misura: CardSize;
  }
  let { misura }: Props = $props();

  const adesso = $derived(orologio.adesso);
  const settimane = $derived(settimaneMese(adesso.getFullYear(), adesso.getMonth()));
  const nomeMese = $derived(maiuscola(adesso.toLocaleDateString('it-IT', { month: 'long' })));
  const tutti = $derived(impegni(luma.stato));
  const conImpegni = $derived(
    new Set(
      tutti
        .filter((e) => e.inizio.getFullYear() === adesso.getFullYear() && e.inizio.getMonth() === adesso.getMonth())
        .map((e) => e.inizio.getDate()),
    ),
  );
  const prossimi = $derived(tutti.filter((e) => e.fine.getTime() >= adesso.getTime()).slice(0, 3));
  const iniziali = ['L', 'M', 'M', 'G', 'V', 'S', 'D'];
</script>

<div class="mese {misura}">
  {#if misura === 'small'}
    <div class="oggi-grande">
      <span class="numero">{adesso.getDate()}</span>
      <span>
        <span class="giorno">{giornoSettimana(adesso)}</span>
        <span class="nome-mese">{nomeMese}</span>
      </span>
    </div>
  {:else}
    <div class="griglia-box">
      <div class="testa">{nomeMese} {adesso.getFullYear()}</div>
      <div class="griglia" style="--righe:{settimane.length}">
        {#each iniziali as g, i (i)}<span class="intestazione">{g}</span>{/each}
        {#each settimane.flat() as d, i (i)}
          <span class="casella" class:oggi={d === adesso.getDate()} class:festivo={i % 7 === 6}>
            <span class="num">{d ?? ''}</span>
            {#if d && conImpegni.has(d)}<span class="punto"></span>{/if}
          </span>
        {/each}
      </div>
    </div>
    {#if misura === 'large'}
      <ul class="prossimi">
        {#each prossimi as e (e.id)}
          <li>
            <span class="quando">{e.inizio.toLocaleDateString('it-IT', { day: 'numeric', month: 'short' })}{e.tuttoIlGiorno ? '' : `, ${ora(e.inizio)}`}</span>
            <span class="titolo">{e.titolo}</span>
          </li>
        {:else}
          <li class="vuoto">Nessun impegno in vista</li>
        {/each}
      </ul>
    {/if}
  {/if}
</div>

<style>
  .mese {
    position: absolute;
    inset: 0;
    padding: 16px 20px;
    display: flex;
    gap: 20px;
  }
  .griglia-box {
    flex: none;
    width: 178px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .testa {
    font-size: 16px;
    font-weight: 700;
  }
  .griglia {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    grid-template-rows: 18px repeat(var(--righe), 1fr);
    flex: 1;
    text-align: center;
    font-size: 12px;
    font-weight: 600;
  }
  .intestazione {
    color: var(--luma-alpha-text-55);
    font-size: 11px;
  }
  .casella {
    position: relative;
    display: grid;
    place-items: center;
    font-variant-numeric: tabular-nums;
  }
  .num {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
  }
  .festivo {
    color: var(--luma-accent-light);
  }
  .oggi .num {
    background: var(--luma-accent);
    color: var(--luma-text);
    font-weight: 800;
  }
  .punto {
    position: absolute;
    left: calc(50% - 2px);
    bottom: -1px;
    width: 4px;
    height: 4px;
    border-radius: 50%;
    background: var(--luma-accent);
  }
  .oggi .punto {
    background: var(--luma-text);
  }
  .prossimi {
    list-style: none;
    margin: 0;
    padding: 4px 0 0;
    display: flex;
    flex-direction: column;
    gap: 14px;
    min-width: 0;
    flex: 1;
  }
  .prossimi li {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .quando {
    font-size: 13px;
    font-weight: 600;
    color: var(--luma-accent-light);
  }
  .titolo {
    font-size: 15px;
    font-weight: 600;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .vuoto {
    font-size: 14px;
    color: var(--luma-alpha-text-70);
  }
  .oggi-grande {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .numero {
    font-size: 52px;
    font-weight: 800;
    line-height: 56px;
    color: var(--luma-accent);
  }
  .giorno,
  .nome-mese {
    display: block;
  }
  .giorno {
    font-size: 17px;
    font-weight: 700;
  }
  .nome-mese {
    font-size: 14px;
    font-weight: 500;
    color: var(--luma-alpha-text-70);
  }
</style>
