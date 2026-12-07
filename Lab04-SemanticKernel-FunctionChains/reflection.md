# Reflection: Lab 4

Shubhashish Garimella (24215225)

**Why did you select this particular application?**
I have been building QualityLens across these labs, and the statistical quality analysis tool my startup team is working on uses the same ideas. A shift quality report is a real routine with a fixed order of steps, so it fits a function chain naturally. Lab 2 also showed me that a language model gets control limits and Cpk wrong, so I wanted a version where every number comes from code.

**What is the role of Semantic Kernel in your application?**
Semantic Kernel is the layer that holds the functions and calls them. Each function is registered as a plugin function with a name, a description and typed parameters, and the service wrapper calls them by name through `kernel.invoke()`. This means the wrapper does not need to import or know the plugin classes to run them, and the same registered functions could later be offered to a language model as tools without changing them.

**What functions did you develop, and how are they connected?**
Five functions in three plugins: `load_measurements` and `clean_measurements` (data), `check_stability` and `assess_capability` (spc), and `write_report` (report). Each takes the JSON produced by the previous one, adds its own section and passes everything forward. For example, the spec limits are given once to the cleaning step and the capability step reads them from the data it receives.

**How does the service wrapper manage function execution?**
`QualityWorkflowService` creates the kernel and registers the plugins. `run_chain` takes a list of steps, runs them in order, puts each output into the next step's input argument, prints a one-line summary with the time taken, saves every intermediate result to `outputs/`, and stops at the first failure while recording which step failed and why.

**How does function chaining improve data processing and automation?**
One call produces the whole report, and the order of the steps is enforced, so capability is never quoted before stability is checked. Because every intermediate result is saved, I can open any step's output and see exactly where a number came from. The fleet summary showed the other benefit: the same chain ran for three machines with no extra code.

**What challenges did you encounter, and how did you resolve them?**
Semantic Kernel wraps errors from my functions inside its own exception, so at first the user only saw "Error occurred while invoking function". I wrote a helper that follows the error back to its original cause. The library also printed a long log for every failure, which I silenced so the wrapper's message is the only one shown. Deciding what counts as a bad reading was harder than expected: the rule had to remove the 25.150 recording error in M3 without removing the real drift, so I used the distance from the median compared with the tolerance width. Finally, the first full run printed long machine-specific file paths in error messages and saved logs, so I made `main.py` run from its own folder and use relative paths.

**How would you extend your application to solve a more complex data science problem?**
I would set control limits from a stable baseline period instead of the whole run, since the M3 drift currently pulls the centre line and causes early signals. I would also add a branching step that picks the right chart for the data (X-bar and R for subgroups), connect the chain to the Lab 3 FastAPI service as an endpoint, and add an optional local model through Ollama to write the report narrative from the computed JSON, keeping all calculations in code.
