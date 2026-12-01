Why TinyWiny?
TinyWiny was developed to address practical limitations encountered when designing and preparing large, highly repetitive microstructures using a conventional CAD → STL → DeScribe workflow.

Conventional workflow
CAD design → STL generation → STL import into DeScribe → Slicing → GWL generation → Writing

For structures containing very large numbers of repeated microscale features, this workflow can become computationally expensive. Repeated parametric objects must first be converted into a triangulated STL representation, potentially producing very large meshes before slicing even begins.

TinyWiny workflow
Parametric design → .twbuild → Direct geometry reconstruction and slicing → GWL generation → Writing

Instead of using STL as the intermediate representation, TinyWiny preserves the design parametrically in the .twbuild format and reconstructs only the geometry required during slicing.

Main Advantages
Avoids the CAD-to-STL bottleneck
Repetitive microstructures are defined parametrically rather than requiring every feature to be represented by a large triangular mesh.

No mandatory intermediate STL
The .twbuild file stores the exact design parameters, pillar profiles, array definition, placements, substrate information, coordinate system and model bounds. STL export remains available when required, but it is not necessary for the TinyWiny slicing workflow.

Reduced dependence on one enormous geometry representation
The slicer processes the parametric model directly and spatially filters geometry according to the region currently being processed. This is particularly useful for large arrays of repeated microstructures.

Independent writing-cell generation
The design can be divided into rectangular or hexagonal XY writing blocks as well as Z blocks. Each non-empty writing cell can be calculated and exported independently rather than treating the entire structure as one monolithic writing dataset.

Multiple independent print jobs
Large structures can be divided into 1, 2, 4 or 8 XY job sectors, with configurable stitching overlap and rotation. TinyWiny can generate the individual jobs together with a master GWL job.

Multicore slicing
Independent writing cells can be processed concurrently using multiple CPU processes. The number of worker processes can be selected according to the available logical CPU cores.

Bounded multiprocessing
TinyWiny does not submit the complete slicing problem to memory at once. The multiprocessing scheduler maintains a bounded number of tasks in flight, helping control memory and inter-process communication overhead when handling large jobs.

Spatially selective geometry calculation
During cell generation, geometry calculations are restricted to the relevant spatial region. Pillar candidates are spatially filtered and substrate cross-sections are cached per process, reducing unnecessary repeated calculations.

Adaptive or fixed Z slicing
Users can choose conventional fixed layer spacing or adaptive Z slicing, allowing layer resolution to respond to changes in geometry.

Integrated toolpath generation
TinyWiny generates shells, solid hatching, rectangular or triangular scaffolds, and top/bottom skins directly from the parametric geometry.

Control over writing-block strategy
XY block dimensions, rectangular or hexagonal block geometry, XY overlap, Z-block height, Z overlap, rotation, offsets and block writing order can be configured by the user.

Designed for very large microstructure arrays
Because repeated features remain parametric until they are needed for slicing, the workflow is intended to scale more effectively than explicitly triangulating every repeated feature before importing the complete structure into another slicer.

Traceable output
The slicer produces individual GWL writing-cell files together with a print manifest, slicing/export settings and a human-readable record of the parameters used to generate the job.

Conceptual Difference
Conventional approach

CAD model
↓
Potentially very large triangulated STL
↓
Load complete mesh into slicing software
↓
Slice complete structure
↓
GWL

TinyWiny

Parametric microstructure definition
↓
Compact .twbuild representation
↓
Spatially selective geometry reconstruction
↓
Parallel slicing into independent XY/Z writing cells
↓
Multiple GWL files / jobs
↓
Master GWL job

This approach is particularly intended for microstructures containing large arrays of repeated features, where explicit representation of every feature as STL triangles can create unnecessary computational and memory overhead.
