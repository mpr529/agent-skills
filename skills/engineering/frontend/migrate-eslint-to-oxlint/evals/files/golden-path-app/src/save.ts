export async function save(id: string): Promise<void> {
  void id;
}

export function onSubmit(id: string) {
  // eslint-disable-next-line @typescript-eslint/no-floating-promises
  save(id);
}

export function debug(x: unknown) {
  // eslint-disable-next-line no-console
  console.log(x);
}
