# Learning Reflection

**Shubhashish Garimella | Reg. No. 24215225 | Lab 3: FastAPI Service with Custom Actions**

## 1. Why did you select this particular application?

I chose statistical quality control because it connects directly to work I am already doing. As part of our student startup at CIIC, we are building a statistical quality analysis tool for manufacturers, so I wanted to understand the core calculations (capability indices and control charts) properly by implementing them myself rather than relying on a library. It is also a domain where data science leads to a clear decision on the shop floor: re-centre a machine, replace a tool, or check a gauge.

## 2. How does your API address a data science problem?

The raw data is just a column of diameters. The API turns it into decisions by applying three statistical methods. Capability analysis compares the spread of the process with the tolerance and estimates the defect rate using the normal distribution. The I-MR control chart separates random variation from special causes using run rules. Outlier detection flags readings that are probably errors and shows how much they distort the mean and standard deviation. Because the methods accept any list of numbers through POST requests, the same service can be used on new data without changing the code.

## 3. What custom actions did you implement?

1. **Process capability analysis** (`POST /analyze/capability`): Cp, Cpk, Pp, Ppk, sigma level, observed and expected defects, with a written interpretation.
2. **Control chart analysis** (`POST /analyze/control-chart`): I-MR chart limits and three run rules (beyond 3σ, 8 in a row on one side, 6 in a row trending).
3. **Outlier detection** (`POST /analyze/outliers`): IQR (Tukey's fences) or z-score, with adjustable threshold.
4. **Machine report** (`GET /machines/{machine_id}/report`): combines all three on one machine and gives a recommended action.

## 4. What is the significance of the OpenAPI specification?

The OpenAPI specification is a machine-readable contract that describes every endpoint, its parameters, the shape of the request and response, and the possible errors. FastAPI generated it automatically from my type hints, Pydantic models, docstrings and tags, so the documentation can never fall out of date with the code. Swagger UI and ReDoc are both built from this one file, which meant I could test every endpoint in the browser without writing a client. Other tools can also read it to generate client code or to let an AI agent call the API as a "tool", which is relevant to agentic AI.

## 5. What challenges did you encounter, and how did you resolve them?

- **Choosing the right standard deviation.** Using the ordinary standard deviation everywhere would make Cp and Pp identical and hide any drift. I had to understand the difference between short-term and long-term variation: Cp and Cpk use the within sigma (average moving range divided by d₂ = 1.128), while Pp and Ppk use the overall sigma. With this, machine M3 shows Pp far below Cp, which correctly reveals its drift.
- **Validation error format.** The default 422 response from FastAPI was long and hard to read. I wrote a custom exception handler that returns only the field and the message.
- **Inputs that are valid but cannot be analysed.** A list where every value is the same passes validation but makes the standard deviation zero, which caused a division by zero. I created a custom `AnalysisError` that returns a 400 response with an explanation.
- **False signals caused by one spike.** When I tested the control chart with a single large spike, it also reported "8 points in a row below the centre line" for six ordinary points. The spike had pulled the mean (the centre line) upward, so normal points ended up below it. I fixed this with revised control limits: points beyond the limits are excluded and the limits are recalculated until nothing new falls outside. After the fix, the same test reports only the spike, and I added a test so this cannot come back.

## 6. What improvements would you make in the future?

- Add Phase I / Phase II control charts: fit limits on a baseline and monitor new data against them.
- Add a normality test (e.g. Anderson-Darling) before reporting capability, and a warning if the data is not normal.
- Accept CSV uploads so users can analyse their own files.
- Return control chart images (matplotlib) in addition to the numbers.
- Store measurements in a database (SQLite) and add a POST endpoint to record new measurements in real time.
- Support X̄-R charts for data collected in subgroups.
