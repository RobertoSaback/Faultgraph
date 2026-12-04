terraform {
  required_version = ">= 1.9"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = var.region

  # A plan or an apply against any other account fails before it reads anything.
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      Project     = "FaultGraph"
      Environment = "lab"
      Owner       = var.owner
      ExpiresOn   = var.expires_on
    }
  }
}
