Optional<OrderRecord> orderRecord = orderRepository.findByOrdId(ctx.getWsOrdId());
orderRecord.orElseThrow();

ctx.setWsLineTotal(CobolMath.multiply(ctx.getWsPrice(), ctx.getWsQty()));