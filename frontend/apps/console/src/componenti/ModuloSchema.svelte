<script lang="ts">
  // Modulo generato da uno JSON Schema (piano, sezione 7: le configurazioni di
  // nodi, connettori e routine si generano dal loro schema). Copre i casi usati
  // dai nostri schemi: oggetti, booleani, numeri, testi, date e ore, scelte da
  // un elenco, elenchi, valori facoltativi e oneOf con un campo "type" costante.
  import ModuloSchema from './ModuloSchema.svelte';

  export interface Schema {
    type?: string;
    title?: string;
    description?: string;
    properties?: Record<string, Schema>;
    enum?: unknown[];
    /** nomi da mostrare al posto dei valori di enum */
    nomi?: string[];
    /** enum mostrato come pulsanti affiancati invece che come tendina */
    pulsanti?: boolean;
    const?: unknown;
    items?: Schema;
    oneOf?: Schema[];
    anyOf?: Schema[];
    format?: string;
    pattern?: string;
    maxLength?: number;
    minimum?: number;
    maximum?: number;
    default?: unknown;
  }

  interface Props {
    schema: Schema;
    valore: unknown;
    onchange: (v: unknown) => void;
    etichetta?: string;
    /** completa lo schema di un campo con ciò che c'è in casa, per esempio l'elenco dei dispositivi */
    adatta?: (nome: string, schema: Schema, oggetto: Record<string, unknown>) => Schema;
  }
  let { schema: ricevuto, valore, onchange, etichetta = '', adatta = (_, s) => s }: Props = $props();

  // "X oppure null" è un campo facoltativo di tipo X.
  const facoltativo = $derived(!!ricevuto.anyOf?.some((s) => s.type === 'null'));
  const schema = $derived<Schema>(
    facoltativo ? { ...ricevuto.anyOf!.find((s) => s.type !== 'null'), ...ricevuto, type: ricevuto.anyOf![0].type } : ricevuto,
  );
  const vuoto = $derived(facoltativo ? null : undefined);

  const oggetto = $derived((valore ?? {}) as Record<string, unknown>);

  function campo(nome: string, v: unknown) {
    onchange({ ...oggetto, [nome]: v });
  }

  // oneOf con {type: {const: ...}}: si sceglie la forma, poi si compilano i suoi campi.
  const forme = $derived(schema.oneOf ?? []);
  const formaAttuale = $derived(forme.find((f) => f.properties?.type?.const === oggetto.type) ?? forme[0]);

  function scegliForma(tipo: string) {
    onchange({ type: tipo });
  }

  const ORA = '^([01]\\d|2[0-3]):[0-5]\\d$';
  const tipoTesto = $derived(schema.format === 'date' ? 'date' : schema.pattern === ORA ? 'time' : 'text');

  function nuovoElemento(s: Schema): unknown {
    if (s.default !== undefined) return s.default;
    return s.type === 'object' ? {} : s.type === 'string' ? '' : undefined;
  }

  function leggiJson(campo: HTMLTextAreaElement) {
    let v: unknown;
    try {
      v = JSON.parse(campo.value);
    } catch {
      campo.setCustomValidity('Correggi il JSON prima di salvare.');
      campo.reportValidity();
      return;
    }
    campo.setCustomValidity('');
    onchange(v);
  }
</script>

{#if forme.length}
  <fieldset>
    {#if etichetta}<legend>{etichetta}</legend>{/if}
    <select value={oggetto.type as string} onchange={(e) => scegliForma(e.currentTarget.value)}>
      {#each forme as f (String(f.properties?.type?.const))}
        <option value={f.properties?.type?.const as string}>{f.title ?? String(f.properties?.type?.const)}</option>
      {/each}
    </select>
    {#each Object.entries(formaAttuale?.properties ?? {}).filter(([k]) => k !== 'type') as [nome, sotto] (nome)}
      <ModuloSchema
        schema={adatta(nome, sotto, oggetto)}
        valore={oggetto[nome]}
        etichetta={sotto.title ?? nome}
        {adatta}
        onchange={(v) => campo(nome, v)}
      />
    {/each}
  </fieldset>
{:else if schema.type === 'object' || schema.properties}
  <fieldset>
    {#if etichetta}<legend>{etichetta}</legend>{/if}
    {#each Object.entries(schema.properties ?? {}) as [nome, sotto] (nome)}
      <ModuloSchema
        schema={adatta(nome, sotto, oggetto)}
        valore={oggetto[nome]}
        etichetta={sotto.title ?? nome}
        {adatta}
        onchange={(v) => campo(nome, v)}
      />
    {/each}
  </fieldset>
{:else if schema.type === 'boolean'}
  <label class="spunta">
    <input
      type="checkbox"
      checked={(valore ?? schema.default ?? false) as boolean}
      onchange={(e) => onchange(e.currentTarget.checked)}
    />
    {etichetta}
  </label>
{:else if schema.enum && schema.pulsanti}
  {@const scelto = valore ?? schema.default}
  <fieldset class="scelte">
    <legend>{etichetta}</legend>
    {#each schema.enum as x, i (String(x))}
      <button type="button" aria-pressed={scelto === x} onclick={() => onchange(x)}>
        {schema.nomi?.[i] ?? String(x)}
      </button>
    {/each}
  </fieldset>
{:else if schema.enum}
  <label class="campo">
    {etichetta}
    <select
      value={String(valore ?? schema.default ?? '')}
      onchange={(e) => onchange(schema.enum!.find((x) => String(x) === e.currentTarget.value) ?? vuoto)}
    >
      {#if facoltativo || (valore ?? schema.default) === undefined}
        <option value="">{facoltativo ? 'Qualsiasi' : 'Scegli…'}</option>
      {/if}
      {#each schema.enum as x, i (String(x))}<option value={String(x)}>{schema.nomi?.[i] ?? String(x)}</option>{/each}
    </select>
  </label>
{:else if schema.type === 'array' && schema.items?.enum && schema.pulsanti}
  {@const scelti = (valore ?? []) as unknown[]}
  <fieldset class="scelte">
    <legend>{etichetta}</legend>
    {#each schema.items.enum as x, i (String(x))}
      <button
        type="button"
        aria-pressed={scelti.includes(x)}
        onclick={() => onchange(scelti.includes(x) ? scelti.filter((y) => y !== x) : [...scelti, x])}
      >
        {schema.items.nomi?.[i] ?? String(x)}
      </button>
    {/each}
    {#if schema.description}<p class="nota">{schema.description}</p>{/if}
  </fieldset>
{:else if schema.type === 'array' && schema.items?.enum}
  {@const scelti = (valore ?? []) as unknown[]}
  <fieldset>
    <legend>{etichetta}</legend>
    {#each schema.items.enum as x, i (String(x))}
      <label class="spunta">
        <input
          type="checkbox"
          checked={scelti.includes(x)}
          onchange={(e) => onchange(e.currentTarget.checked ? [...scelti, x] : scelti.filter((y) => y !== x))}
        />
        {schema.items.nomi?.[i] ?? String(x)}
      </label>
    {/each}
  </fieldset>
{:else if schema.type === 'array' && schema.items}
  {@const elementi = (valore ?? schema.default ?? []) as unknown[]}
  <fieldset>
    <legend>{etichetta}</legend>
    {#if schema.description}<p class="nota">{schema.description}</p>{/if}
    {#each elementi as x, i (i)}
      <div class="elemento">
        <div>
          <ModuloSchema schema={schema.items} valore={x} {adatta} onchange={(v) => onchange(elementi.with(i, v))} />
        </div>
        <button type="button" aria-label="Togli {etichetta} {i + 1}" onclick={() => onchange(elementi.toSpliced(i, 1))}>
          Togli
        </button>
      </div>
    {/each}
    <button type="button" onclick={() => onchange([...elementi, nuovoElemento(schema.items!)])}>
      Aggiungi a “{etichetta}”
    </button>
  </fieldset>
{:else if schema.type === 'integer' || schema.type === 'number'}
  <label class="campo">
    {etichetta}
    <input
      type="number"
      min={schema.minimum}
      max={schema.maximum}
      step={schema.type === 'integer' ? 1 : 'any'}
      value={(valore ?? schema.default ?? '') as number}
      onchange={(e) => onchange(e.currentTarget.value === '' ? vuoto : Number(e.currentTarget.value))}
    />
  </label>
{:else if schema.type === 'string'}
  <label class="campo">
    {etichetta}
    <input
      type={tipoTesto}
      maxlength={schema.maxLength}
      value={(valore ?? schema.default ?? '') as string}
      onchange={(e) => onchange(e.currentTarget.value || vuoto)}
    />
    {#if schema.description}<span class="nota">{schema.description}</span>{/if}
  </label>
{:else}
  <label class="campo">
    {etichetta} (JSON)
    <textarea
      value={JSON.stringify(valore ?? null, null, 2)}
      oninput={(e) => e.currentTarget.setCustomValidity('')}
      onchange={(e) => leggiJson(e.currentTarget)}></textarea>
  </label>
{/if}

<style>
  fieldset {
    border: 1px solid var(--luma-alpha-text-10);
    border-radius: 12px;
    padding: 10px 12px;
    margin: 0 0 12px;
  }
  legend {
    font-weight: 700;
    font-size: 13px;
  }
  .elemento {
    display: flex;
    gap: 8px;
    align-items: start;
  }
  .elemento > div {
    flex: 1;
    min-width: 0;
  }
  .scelte {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    border: 0;
    padding: 0;
  }
  .scelte legend {
    font-size: 13px;
    font-weight: 600;
    margin-bottom: 6px;
    padding: 0;
  }
  .scelte button {
    border-radius: 999px;
    font-weight: 500;
    background: var(--luma-surface);
    box-shadow: inset 0 0 0 1px var(--luma-alpha-text-14);
  }
  .scelte .nota {
    width: 100%;
    margin: 0;
  }
  .scelte button[aria-pressed='true'] {
    box-shadow: none;
    background: var(--luma-accent);
    color: var(--luma-su-accento);
    font-weight: 600;
  }
  .spunta {
    display: flex;
    gap: 8px;
    align-items: center;
    margin-bottom: 8px;
  }
</style>
