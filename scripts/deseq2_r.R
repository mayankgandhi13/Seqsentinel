# R DESeq2 on a count matrix exactly as given, for the pydeseq2 cross-check
# (scripts/r_deseq2_crosscheck.py calls this once per dataset).
#
# Usage:
#   Rscript scripts/deseq2_r.R counts.csv coldata.csv "<design>" <factor> <numerator> <denominator> <alpha> out.csv
#
# counts.csv is samples x genes, the orientation pydeseq2 receives. coldata.csv has one row per
# sample. Every variable in the design is turned into a factor. All other settings are DESeq2's
# defaults, as pydeseq2's are in the benchmark analyses.

suppressPackageStartupMessages(library(DESeq2))

a <- commandArgs(trailingOnly = TRUE)
counts <- read.csv(a[1], row.names = 1, check.names = FALSE)
coldata <- read.csv(a[2], row.names = 1, check.names = FALSE)
design <- as.formula(a[3])

cts <- t(as.matrix(counts))
stopifnot(all(cts == round(cts)))
storage.mode(cts) <- "integer"
coldata <- coldata[colnames(cts), , drop = FALSE]
for (v in all.vars(design)) coldata[[v]] <- factor(coldata[[v]])

dds <- DESeqDataSetFromMatrix(cts, coldata, design)
dds <- DESeq(dds, quiet = TRUE)
res <- results(dds, contrast = c(a[4], a[5], a[6]), alpha = as.numeric(a[7]))
write.csv(as.data.frame(res), a[8])
