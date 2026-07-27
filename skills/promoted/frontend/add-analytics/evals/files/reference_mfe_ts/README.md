# direct-export

`direct-export` is an example of a monorepo subpackage that provides its source just using typescript files

```json
{
  "exports": {
    ".": "./src/index.ts"
  }
}
```

It has the main benefit of being easier to configure, and not require a build step for type or source generation but has downsides when implemented at scale.

Use this type of package if you're interested in using subpackages for just organizational reasons. For repos that are large, or have unique constraints requiring individual subpackage deploys, see the other package examples in [`packages/`](/packages)
