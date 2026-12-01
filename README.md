# TinyWiny NanoRR

[![DOI](https://zenodo.org/badge/github/1479260567.svg)](https://doi.org/10.5281/zenodo.24718785)

### Parametric CAD and direct GWL slicing for two-photon polymerization (2PP)

**Version 1.0.0 · Python · MIT License**

TinyWiny NanoRR is an independent Python-based software project for designing, slicing and preparing large, repetitive microstructures for two-photon polymerization (2PP) and Nanoscribe GWL workflows.

The software eliminates the mandatory intermediate STL conversion step by preserving the parametric geometry in a dedicated `.twbuild` file format and reconstructing the geometry directly during slicing. Optional STL export remains available.

## Table of Contents

- [TinyWiny Workflow](#tinywiny-workflow)
- [Getting Started](#getting-started)
- [Basic Workflow](#basic-workflow)
- [Why TinyWiny?](#why-tinywiny)
- [Main Advantages](#main-advantages)
- [Parametric CAD Features](#parametric-cad-features)
- [Slicer Features](#slicer-features)
- [The .twbuild Format](#the-twbuild-format)
- [Generated Output Files](#generated-output-files)
- [Conceptual Difference](#conceptual-difference)
- [Current Limitations](#current-limitations)
- [Repository Structure](#repository-structure)
- [Applications](#applications)
- [Citation](#citation)
- [Contributing](#contributing)
- [Disclaimer](#disclaimer)
- [License](#license)

## TinyWiny Workflow

TinyWiny provides a parametric design-to-GWL workflow for large and repetitive microstructures.

### 1. Parametric microstructure generation

![TinyWiny parametric microstructure generator](images/Parametric-P3.JPG)

Example parametric array containing 641 micropillars. The user defines the substrate, cylindrical micropillars, array distribution and additional geometry through an interactive graphical interface. The design can be exported directly as `.twbuild` for subsequent slicing, while STL export remains available when required.

### 2. Direct .twbuild slicing

![TinyWiny direct parametric slicer](images/Slice-P1.JPG)

TinyWiny reconstructs cross-sectional geometry from `.twbuild` and divides the structure into independent XY/Z writing cells. Writing-block geometry, overlap, toolpaths, writing parameters and multiprocessing can be configured by the user.

### 3. Master GWL job generation

![TinyWiny master GWL job in DeScribe](images/Master%20Job-P5.JPG)

Example master GWL job opened for visual verification in DeScribe. Independently generated writing cells are assembled using stage positioning commands and GWL includes.

### 4. Independent print jobs

![TinyWiny independent GWL print job](images/Describe-P2.JPG)

Example of an independently generated GWL print job. Large structures can be separated into multiple XY job sectors while retaining a common model coordinate system.

## Getting Started

### Requirements

- Python 3 (Python 3.15.0 reported as tested in the original project documentation; dependency availability may vary by Python version).
- Tkinter for the graphical interfaces.
- Shapely for geometric calculations and slicing.
- Matplotlib for optional 3D previews in the CAD generator.

### Installation

Download the repository or clone it using Git:

```bash
git clone https://github.com/RamR9/tinywiny_nano-v1RR.git
cd tinywiny_nano-v1RR
```

Install the required third-party packages:

```bash
python -m pip install shapely matplotlib
```

Tkinter is normally included with standard Windows Python installations. On some Linux distributions it must be installed separately through the system package manager.

### Running TinyWiny

Parametric CAD / `.twbuild` generator:

```bash
python tinywiny_nano-v1RR.py
```

GWL slicer:

```bash
python tw-Slice-v1RR.py
```

On Windows, `py` can be used instead of `python` if required.

## Basic Workflow

1. Run the TinyWiny parametric microstructure generator.
2. Define a supported substrate, support/scaffold, cylindrical micropillars and other required geometry.
3. Configure array pitch, distribution and edge clearances.
4. Calculate and preview the structure.
5. Export the parametric design as a `.twbuild` file.
6. Open the `.twbuild` file with the TinyWiny slicer.
7. Configure slicing, writing cells, toolpaths, laser parameters and multiprocessing.
8. Preview the selected cross-section and writing blocks.
9. Export the GWL job and associated files.
10. Open and verify the generated GWL job in DeScribe before machine use.

**Important:** The CAD generator supports some geometry features not yet implemented in the slicer. Refer to [Current Limitations](#current-limitations) before exporting a printing job. Always verify generated GWL files and writing parameters in DeScribe before using them on fabrication equipment.

## Why TinyWiny?

TinyWiny was developed to address practical limitations encountered when designing and preparing large, highly repetitive microstructures using a conventional CAD → STL → DeScribe workflow.

### Conventional workflow

```text
CAD design → STL generation → STL import into DeScribe
           → Slicing → GWL generation → Writing
```

For structures containing very large numbers of repeated microscale features, this workflow can become computationally expensive. Repeated parametric objects must first be converted into a triangulated STL representation, potentially producing very large meshes before slicing even begins.

### TinyWiny workflow

```text
Parametric design → .twbuild → Geometry reconstruction
                  → Direct slicing → GWL generation → Writing
```

Instead of using STL as the intermediate representation, TinyWiny preserves the design parameters in `.twbuild` and reconstructs the required geometry during slicing. DeScribe remains useful for verification of the generated GWL job.

## Main Advantages

### Avoids the CAD-to-STL bottleneck

Repetitive microstructures are defined parametrically rather than requiring every feature to be represented by a large triangular mesh before slicing.

### No mandatory intermediate STL

The `.twbuild` file stores design parameters, pillar profiles, array definitions, placements, substrate information, coordinate system and model bounds. STL export remains available but is not necessary for the direct slicing workflow.

### Reduced dependence on one enormous geometry representation

The slicer processes the parametric model directly and spatially filters geometry according to the region currently being processed. This is particularly useful for large arrays of repeated microstructures.

### Independent writing-cell generation

The design can be divided into rectangular or hexagonal XY writing blocks as well as Z blocks. Each nonempty writing cell is calculated and exported independently rather than treating the entire structure as one monolithic writing dataset.

### Multiple independent print jobs

Large structures can be divided into 1, 2, 4 or 8 XY job sectors, with configurable stitching overlap and rotation. For split jobs, TinyWiny generates the individual jobs together with a master GWL job.

### Multicore slicing

Independent writing cells can be processed concurrently using multiple CPU processes. The number of worker processes can be selected according to the available logical CPU cores.

### Bounded multiprocessing

The multiprocessing scheduler keeps at most twice the number of worker processes in-flight as tasks, helping control memory and inter-process communication overhead when handling large jobs. This does not impose a fixed limit on total memory consumption.

### Spatially selective geometry calculation

During writing-cell generation, geometry calculations are restricted to the relevant spatial region. Pillar candidates are spatially filtered and substrate cross-sections are cached per process, reducing unnecessary repeated calculations.

### Adaptive or fixed Z slicing

Users can choose fixed layer spacing or adaptive Z slicing. The adaptive algorithm adjusts layer spacing within configured limits based on changes in cross-sectional geometry. Selected critical heights are also included in the slicing schedule.

### Integrated toolpath generation

TinyWiny generates shell contours, solid hatching, rectangular or triangular scaffolds, and top/bottom skins from the reconstructed geometry.

### Control over writing-block strategy

XY block dimensions, rectangular or hexagonal block geometry, XY overlap, Z-block height, Z overlap, rotation, offsets and block writing order can be configured by the user.

### Designed for very large microstructure arrays

Because repeated features remain parametric until they are needed for slicing, the workflow is intended to scale more effectively than explicitly triangulating every repeated feature before importing the complete structure into another slicer. Actual speed and memory improvements depend on geometry, slicing settings and available hardware; comparative benchmarks are not currently provided.

### Traceable output

The slicer produces individual GWL writing-cell files together with a print manifest, slicing/export settings and a human-readable record of the parameters used to generate the job.

## Parametric CAD Features

**Script:** `tinywiny_nano-v1RR.py`

- Interactive Tkinter graphical interface.
- Solid disk, annular ring, spherical-top disk, rectangular plate, square, hexagonal and diamond substrate generation.
- Adjustable substrate dimensions and thickness.
- Optional lower support disk and side extension.
- Generic flat-top cylindrical micropillars with adjustable diameter and height.
- Square and hexagonal pillar arrays.
- Adjustable X/Y pitch and inner/outer edge clearances.
- Automatic pillar positioning and surface-normal orientation on curved substrates.
- Optional perimeter wall with a top notch.
- Micropillar count calculation and 2D top-view preview.
- Optional 3D previews of individual pillars, the main body without pillars, and the lower support.
- Binary STL export with configurable mesh tolerance and triangle limit.
- Parametric `.twbuild` export with optional expanded pillar placements and SHA-256 integrity hash.

The public demonstration version uses simple cylindrical microstructures.

## Slicer Features

**Script:** `tw-Slice-v1RR.py`

### Geometry and slicing

- Import of TinyWinyBuild format version 1.
- Verification of the file integrity hash when present.
- Direct reconstruction of cross-sectional geometry.
- Flat circular, annular, rectangular and spherical-top substrate support.
- Vertical and tilted axisymmetric micropillar profiles.
- Lower support and side extension slicing.
- Fixed and adaptive Z-layer generation.

### Toolpath strategies

- Configurable shell count and shell spacing.
- Solid hatch filling with alternating layer directions.
- Shell + Scaffold filling mode.
- Rectangular and triangular scaffold patterns.
- Configurable scaffold wall and floor spacing.
- Automatic top and bottom skin regions with configurable thickness and hatch spacing.
- Configurable laser power and scan speed.

### Writing blocks and job management

- Rectangular and hexagonal XY writing blocks.
- Configurable XY dimensions, rotation and offsets.
- Adjustable XY and Z overlap.
- Configurable Z-block height.
- Serpentine, center-outward and nearest-neighbor block ordering.
- Independent GWL generation for each nonempty XY/Z writing cell.
- Optional split into 2, 4 or 8 XY job sectors, in addition to single-job export.
- Master GWL job generation for split jobs, including configurable between-job wait time.

### Performance and visualization

- Configurable multicore processing.
- Dynamic, bounded task scheduling.
- Per-process substrate cross-section caching.
- Spatial filtering of pillar placements.
- Interactive XY cross-section preview with zoom and pan.
- Optional toolpath and writing-block overlays.
- Export progress reporting.

## The .twbuild Format

`.twbuild` is a JSON-based parametric build representation developed for TinyWiny. It acts as the interface between the CAD generator and the slicing engine.

A file contains:

- Format identifier and version.
- Generator version and creation timestamp.
- Units and coordinate system.
- Substrate geometry and dimensions.
- Optional lower support, side extension and perimeter wall definitions.
- Pillar profile expressed as Z/radius pairs.
- Array distribution parameters and pillar count.
- Optional resolved pillar positions and surface-normal vectors.
- Source parameters and model bounds.
- SHA-256 integrity hash.

Geometry in `.twbuild` is expressed in micrometres (µm). Optional STL exports use millimetres (mm).

The format preserves the parametric representation rather than storing a full STL mesh. Circular cross-sections are approximated numerically during slicing, and tilted pillar sections use local triangulation internally.

## Generated Output Files

| File or directory | Purpose |
| --- | --- |
| `*.twbuild` | Parametric build representation exported by the CAD generator. |
| `*.stl` | Optional binary STL geometry. |
| `*_job.gwl` | Main GWL job with writing settings. |
| `*_data.gwl` | Writing sequence, stage movements and cell-file includes. |
| `*_files/` | Individual GWL files for nonempty writing cells. |
| `print_manifest.csv` | Cell positions, sequence, Z ranges, trajectory counts and writing lengths. |
| `export_settings.json` | Machine-readable slicing and export settings. |
| `export_parameters.txt` | Human-readable parameter record. |
| `MASTER_job.gwl` | Combined master job for multi-sector exports. |
| `assembly.json` | Multi-sector assembly information. |
| `part_XX/` | Individual job folders for split exports. |

Keep the generated GWL job files and their associated directories together so relative include paths remain valid.

## Conceptual Difference

### Conventional approach

```mermaid
flowchart TD
    A[CAD model] --> B[Potentially very large triangulated STL]
    B --> C[Load complete mesh into slicing software]
    C --> D[Slice complete structure]
    D --> E[GWL]
```

### TinyWiny

```mermaid
flowchart TD
    A[Parametric microstructure definition] --> B[.twbuild representation]
    B --> C[Spatially selective geometry reconstruction]
    C --> D[Parallel slicing into independent XY/Z writing cells]
    D --> E[Multiple GWL files or jobs]
    E --> F[GWL job assembly]
```

This approach is particularly intended for microstructures containing large arrays of repeated features, where explicit representation of every feature as STL triangles can create unnecessary computational and memory overhead.

## Current Limitations

| Geometry | CAD generator | Slicer |
| --- | --- | --- |
| Solid disk | Supported | Supported |
| Annular ring | Supported | Supported |
| Spherical-top disk | Supported | Supported, tilted pillars require additional verification |
| Rectangular plate | Supported | Supported |
| Square | Supported | Not implemented |
| Hexagon | Supported | Not implemented |
| Diamond | Supported | Not implemented |
| Lower support disk | Supported | Supported |
| Side extension | Supported | Supported |
| Perimeter wall and notch | Supported | Not implemented |
| Cylindrical micropillars | Supported | Supported |

Additional limitations:

- The slicer avoids external STL conversion but is not entirely mesh-free: tilted pillar cross-sections use local triangulation, and circular geometry is represented by polygonal approximations.
- Tilted pillar intersections, end-cap regions and model bounds require further validation.
- The CAD generator's main-body 3D preview intentionally omits the micropillar array.
- The slicer's toolpath preview is limited for large cross-sections and does not display every trajectory in large jobs.
- The STL exporter does not perform a full Boolean union of all overlapping components.
- The GWL output is experimental and machine compatibility has not been established by the code. Opening a job in DeScribe is not equivalent to physical machine validation.
- Stage directions, Z positioning, objective clearance, stitching overlap and possible duplicate exposure must be checked before writing.
- Actual performance and print quality depend on the selected geometry, hardware, process parameters and equipment configuration.

## Repository Structure

```text
tinywiny_nano-v1RR/
├── tinywiny_nano-v1RR.py   # Parametric CAD generator
├── tw-Slice-v1RR.py        # Direct parametric GWL slicer
├── images/                # Workflow screenshots
│   ├── Parametric-P3.JPG
│   ├── Slice-P1.JPG
│   ├── Master Job-P5.JPG
│   ├── Describe-P2.JPG
│   └── README.txt
├── README.md
├── CITATION.cff
├── LICENSE
└── .gitignore
```

## Applications

Potential research and engineering applications include:

- Large repetitive microstructure arrays.
- Micropillar and structured surface fabrication.
- Microfabrication on flat and curved substrates.
- Two-photon polymerization process development.
- Microstructure manufacturing and writing-strategy optimization.
- Computational geometry and parametric additive manufacturing research.
- Investigation of alternative CAD-to-GWL workflows.

## Citation

If you use TinyWiny Nano in your research, please cite this software using the repository's `CITATION.cff` file or GitHub's **Cite this repository** feature.

**Suggested citation:**

Rouhana, R. (2026). *TinyWiny Nano* (Version 1.0.0) [Computer software]. GitHub. https://github.com/RamR9/tinywiny_nano-v1RR

- Author: Rami Rouhana
- Release: 1.0.0
- Release date: December 1, 2026
- License: MIT
- Repository: https://github.com/RamR9/tinywiny_nano-v1RR

## Contributing

Feedback, bug reports and improvement suggestions are welcome through GitHub Issues. When reporting a problem, include your Python version, operating system, relevant slicing parameters and a non-confidential example geometry where possible.

## Disclaimer

TinyWiny Nano is an independent open-source project and is not affiliated with, endorsed by, or maintained by Nanoscribe GmbH.

Nanoscribe and DeScribe are referenced solely to describe the intended two-photon polymerization (2PP) and GWL workflow. Compatibility with every Nanoscribe system or software version is not guaranteed.

Users are responsible for verifying all generated GWL files, writing parameters, stage movements, stitching settings, objective clearance and machine-specific parameters before use on fabrication equipment.

**Always validate generated writing geometry and commands in DeScribe and against the documentation and operating requirements of the specific equipment before machine execution.**

The software is provided as an experimental research and engineering tool without warranty.

## License

TinyWiny Nano is released under the [MIT License](LICENSE).

Copyright (c) 2026 Rami Rouhana
