<script lang="ts">
  // Modulo generato da uno JSON Schema (piano, sezione 7: le configurazioni di
  // nodi e connettori si generano dal loro schema). Copre i casi usati dai
  // nostri schemi: oggetti, booleani, numeri, testi, scelte da un elenco,
  // elenchi di valori ammessi e oneOf con un campo "type" costante.
  import ModuloSchema from './ModuloSchema.svelte';

  export interface Schema {
    type?: string;
    title?: string;
    description?: string;
    properties?: Record<string, Schema>;
    enum?: unknown[];
    const?: unknown;
    items?: Schema;
    oneOf?: Schema[];
    minimum?: number;
    maximum?: number;
    default?: unknown;
  }

  interface Props {
    schema: Schema;
    valore: unknown;
    onchange: (v: unknown) => void;
    etichetta?: string;
  }
  let { schema, valore, onchange, etichetta = '' }: Props = $props();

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
        schema={sotto}
        valore={oggetto[nome]}
        etichetta={sotto.title ?? nome}
        onchange={(v) => campo(nome, v)}
      />
    {/each}
  </fieldset>
{:else if schema.type === 'object' || schema.properties}
  <fieldset>
    {#if etichetta}<legend>{etichetta}</legend>{/if}
    {#each Object.entries(schema.properties ?? {}) as [nome, sotto] (nome)}
      <ModuloSchema
        schema={sotto}
        valore={oggetto[nome]}
        etichetta={sotto.title ?? nome}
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
{:else if schema.enum}
  <label class="campo">
    {etichetta}
    <select
      value={String(valore ?? schema.default ?? '')}
      onchange={(e) => onchange(schema.enum!.find((x) => String(x) === e.currentTarget.value))}
    >
      {#each schema.enum as x (String(x))}<option value={String(x)}>{String(x)}</option>{/each}
    </select>
  </label>
{:else if schema.type === 'array' && schema.items?.enum}
  {@const scelti = (valore ?? []) as unknown[]}
  <fieldset>
    <legend>{etichetta}</legend>
    {#each schema.items.enum as x (String(x))}
      <label class="spunta">
        <input
          type="checkbox"
          checked={scelti.includes(x)}
          onchange={(e) => onchange(e.currentTarget.checked ? [...scelti, x] : scelti.filter((y) => y !== x))}
        />
        {String(x)}
      </label>
    {/each}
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
      onchange={(e) => onchange(e.currentTarget.value === '' ? undefined : Number(e.currentTarget.value))}
    />
  </label>
{:else if schema.type === 'string'}
  <label class="campo">
    {etichetta}
    <input value={(valore ?? schema.default ?? '') as string} onchange={(e) => onchange(e.currentTarget.value)} />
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
  .spunta {
    display: flex;
    gap: 8px;
    align-items: center;
    margin-bottom: 8px;
  }
</style>
