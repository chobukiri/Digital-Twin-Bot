// For the editor only: what Supabase's Deno runtime provides, so VS Code doesn't report it as missing.
// Never deployed and never imported; `npx deno check` uses Deno's real types.
declare module "npm:tweetnacl@1.0.3";
declare module "npm:@supabase/supabase-js@2";

declare const Deno: {
  env: { get(name: string): string | undefined };
  serve(handler: (req: Request) => Response | Promise<Response>): unknown;
  test(name: string, fn: () => void | Promise<void>): void;
};
