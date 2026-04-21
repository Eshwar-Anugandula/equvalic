Optional<CustomerRecord> customerRecord = customerRepository.findByCustId(ctx.getWsCustId());
// Update entity fields as needed
customerRepository.save(customerRecord.orElseThrow());