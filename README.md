# tinywiny_nano-v1RR
P# TinyWiny – Parametric Microstructure Generator

## Overview

TinyWiny is a Python-based design tool developed for microfabrication and two-photon polymerization (2PP) applications.

Its primary purpose is to generate parametric microstructures while eliminating the need for intermediate STL conversion before slicing. Instead of approximating geometries through triangular meshes, the software preserves their parametric definitions in a dedicated `.twbuild` file format for downstream processing and direct slicing.

## Key Features

- Interactive graphical user interface.
- Parametric generation of substrates and microstructure arrays.
- Adjustable cylindrical microstructure dimensions.
- Square and hexagonal array distributions.
- Flat, spherical and polygonal substrates.
- Automatic microstructure positioning and surface-normal orientation.
- Optional support structures, perimeter walls and side extensions.
- Interactive 2D and 3D geometry previews.
- Parametric `.twbuild` export with SHA-256 integrity verification.
- Optional binary STL export.
- Micrometre-based geometry definition.

## Purpose and Advantages

The software establishes an alternative digital manufacturing workflow for high-resolution additive manufacturing, particularly Nanoscribe systems.

**Conventional workflow:**

CAD → STL → Slicing → Manufacturing

**Proposed workflow:**

Parametric design → Parametric data export → Direct slicing → Manufacturing

This approach aims to reduce mesh-related approximation errors, computational overhead and unnecessary data conversion while preserving geometric information throughout the manufacturing workflow.

## Requirements

- Python 3
- Tkinter
- Matplotlib for 3D visualization

## Public Demonstration Version

This version uses generic cylindrical microstructures to demonstrate the parametric generation and export methodology.

The direct slicing engine is a separate component and is not included in this script.
