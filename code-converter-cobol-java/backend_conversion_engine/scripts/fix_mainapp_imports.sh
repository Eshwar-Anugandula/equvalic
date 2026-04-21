#!/bin/bash
# Quick script to add missing imports to MainApplication.java

OUTPUT_DIR="$1"

if [ -z "$OUTPUT_DIR" ]; then
    echo "Usage: ./fix_mainapp_imports.sh <output_directory>"
    exit 1
fi

MAIN_APP="$OUTPUT_DIR/main-module/src/main/java/com/company/cobol/main/MainApplication.java"

if [ ! -f "$MAIN_APP" ]; then
    echo "❌ MainApplication.java not found at: $MAIN_APP"
    exit 1
fi

echo "🔧 Adding missing imports to MainApplication.java..."

# Check if imports already exist
if grep -q "import com.company.util.service.DiscountFinalService;" "$MAIN_APP"; then
    echo "✅ Imports already present"
    exit 0
fi

# Add the imports after the existing imports
sed -i.bak '/import org.springframework.data.jpa.repository.config.EnableJpaRepositories;/a\
import com.company.util.service.DiscountFinalService;\
import com.company.cobol.shared.dto.DiscountFinalProgramContext;
' "$MAIN_APP"

echo "✅ Added missing imports"
echo "📝 Backup saved as: ${MAIN_APP}.bak"
