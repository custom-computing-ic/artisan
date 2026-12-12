# Examples

## Introduction
* `app/`: application structure
* `view/`: visualising structure
* `node/`: general node properties
* `entity/`: about node entities
* `query/`: finding code patterns
* `qresults/`: operations on query results
* `refs/`: references and types
* `loop/`: loop properties
* `functions/`: function declarations and calls
* `conditionals/`: *if* statements

## Intermediate
* `unparse/`: translating AST nodes to source-code
* `instrumentation/`: weaving code on a clone
* `pragmas/`: collecting pragmas, their next/scope links, IDs and `tree()`, replacing them and adding new ones
* `macros/`: macros in the tree, definitions and uses, configuration flags, weaving
* `pmaps/`: property maps

## Advanced
* `tokens/`: accessing tokens
* `exec/`: running a clone and reading its trace
* `tracking/`: following nodes across a commit
* `stats/`: measuring how much of a clone the weaves wrote (`stats()`)

## Runtime
* `memory/`: recording allocation sizes with the Artisan C++ runtime

## Workflow
* a set of common examples explaining how to employ Artisan

