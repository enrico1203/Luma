<script lang="ts">
  // Copertina del brano. Senza immagine dall'API si usa la sfumatura della
  // schermata Musica, fatta con i token.
  interface Props {
    url?: string | null;
    size: number;
    raggio: number;
    decorata?: boolean;
  }
  let { url, size, raggio, decorata = false }: Props = $props();
  let errore = $state(false);
</script>

<div class="copertina" style="width:{size}px;height:{size}px;border-radius:{raggio}px">
  {#if url && !errore}
    <img src={url} alt="" width={size} height={size} onerror={() => (errore = true)} />
  {:else if decorata}
    <span class="cerchio a" aria-hidden="true"></span>
    <span class="cerchio b" aria-hidden="true"></span>
    <span class="cerchio c" aria-hidden="true"></span>
  {/if}
</div>

<style>
  .copertina {
    position: relative;
    flex: none;
    overflow: hidden;
    background: linear-gradient(
      135deg,
      var(--luma-accent-yellow) 0%,
      var(--luma-accent) 50%,
      color-mix(in srgb, var(--luma-accent-red) 55%, var(--luma-su-accento)) 100%
    );
  }
  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .cerchio {
    position: absolute;
    border-radius: 50%;
  }
  .a {
    left: 36.6%;
    top: 36.6%;
    width: 79.3%;
    height: 79.3%;
    box-shadow: inset 0 0 0 2px color-mix(in srgb, var(--luma-knob) 35%, transparent);
  }
  .b {
    left: 48.8%;
    top: 48.8%;
    width: 54.9%;
    height: 54.9%;
    background: color-mix(in srgb, var(--luma-su-accento) 22%, transparent);
  }
  .c {
    left: 12.2%;
    top: 12.2%;
    width: 27.4%;
    height: 27.4%;
    background: color-mix(in srgb, var(--luma-su-accento) 18%, transparent);
  }
</style>
