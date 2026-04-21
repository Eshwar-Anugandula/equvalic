Optional<CustomerRecord> customerRecord = customerRepository.findByCustId(ctx.getWsCustId());
customerRecord.orElseThrow();